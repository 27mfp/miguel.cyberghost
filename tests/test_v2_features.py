"""v2.0 feature tests: split-tunnel DNS exception, integrity audit, hedged addKey, RTT, daemon."""

import json
import subprocess
import sys
import threading
import time
from unittest import mock

import pytest
from runner_support import ROOT, SAMPLE_PUB, load_runner

runner = load_runner()


def test_split_tunnel_lan_enforces_priority_5255_dns_exception():
    """RFC1918 LAN bypass MUST keep CyberGhost DNS 10.0.0.242/243 inside the tunnel at prio 5255."""
    rules = runner.build_split_tunnel_rules(split_lan=True, split_tailscale=True, split_docker=True)
    # Mandatory prio 5255 rules appear first and route both CG DNS IPs to WireGuard table
    assert f"priority 5255 to 10.0.0.243/32 table {runner.NM_SPLIT_ROUTE_TABLE}" in rules
    assert f"priority 5255 to 10.0.0.242/32 table {runner.NM_SPLIT_ROUTE_TABLE}" in rules
    assert "priority 5265 to 100.64.0.0/10 table 52" in rules
    assert "priority 5265 to 10.0.0.0/8 table main" in rules
    assert "priority 5265 to 172.16.0.0/12 table main" in rules
    assert "priority 5265 to 192.168.0.0/16 table main" in rules
    assert "priority 5265 to 172.17.0.0/16 table main" in rules
    assert rules.index(f"priority 5255 to 10.0.0.242/32 table {runner.NM_SPLIT_ROUTE_TABLE}") < rules.index(
        "priority 5265 to 10.0.0.0/8 table main"
    )


def test_split_tunnel_custom_cidrs_validate_strictly():
    rules = runner.build_split_tunnel_rules(custom_cidrs="192.168.50.12/24, 10.99.0.0/16")
    assert "priority 5265 to 192.168.50.0/24 table main" in rules
    assert "priority 5265 to 10.99.0.0/16 table main" in rules

    for bad in ("0.0.0.0/0", "2001:db8::/32", "10.0.0.0/8; rm -rf /", "not-a-cidr"):
        with pytest.raises(ValueError):
            runner.validate_split_cidrs([bad])


def test_nm_profile_args_with_split_tunnel_preserves_full_allowed_ips_and_ipv6_trap():
    args = runner.nm_profile_args(
        "10.2.0.5",
        SAMPLE_PUB,
        "198.51.100.20",
        1337,
        ["10.0.0.243", "10.0.0.242"],
        split_lan=True,
        split_tailscale=True,
        persist=True,
    )
    pairs = dict(zip(args[::2], args[1::2], strict=True))
    assert args[:4] == ["connection", "add", "save", "yes"]
    assert pairs["connection.autoconnect"] == "yes"
    assert pairs["ipv6.method"] == "link-local"
    assert "allowed-ips=0.0.0.0/0;::/0" in pairs["wireguard.peers"]
    assert pairs["ipv4.route-table"] == str(runner.NM_SPLIT_ROUTE_TABLE)
    assert "priority 5255 to 10.0.0.242/32" in pairs["ipv4.routing-rules"]
    # Without its own routes that table is empty and the queries fall through to the LAN.
    assert pairs["ipv4.routes"] == "10.0.0.243/32, 10.0.0.242/32"
    assert "priority 5265 to 100.64.0.0/10 table 52" in pairs["ipv4.routing-rules"]


def test_dns_presets_resolve_and_bind_exclusively():
    assert runner.resolve_dns_servers({}, "quad9") == "9.9.9.9, 149.112.112.112"
    # Closed in November 2026: an old caller gets working DNS instead.
    assert runner.resolve_dns_servers({}, "mullvad") == "10.0.0.243, 10.0.0.242, 1.1.1.1"
    assert runner.resolve_dns_servers({}, "cloudflare") == "1.1.1.2, 1.0.0.2"
    assert runner.resolve_dns_servers({}, "custom", custom_dns="9.9.9.11") == "9.9.9.11"
    assert runner.resolve_dns_servers({}, "cyberghost") == "10.0.0.243, 10.0.0.242, 1.1.1.1"


def test_parse_live_inventory_detailed_preserves_load_city_nospy_and_full():
    raw = [
        {"city": "Madrid", "name": "Madrid-S402-i14", "totalusers": "12", "Max_Users": "50", "full": "0"},
        {"city": "Bucharest", "name": "NoSpyBucharest-S408-i01", "totalusers": "5", "Max_Users": "50", "full": "0"},
        {"city": "Madrid", "name": "Madrid-S401-i01", "totalusers": "50", "Max_Users": "50", "full": "1"},
    ]
    detailed = runner.parse_live_inventory_detailed(raw)
    assert [item["name"] for item in detailed] == [
        "madrid-s402-i14",
        "nospybucharest-s408-i01",
        "madrid-s401-i01",
    ]
    assert detailed[0]["load"] == 24.0
    assert detailed[0]["city"] == "Madrid"
    assert detailed[0]["nospy"] is False
    assert detailed[1]["nospy"] is True
    assert detailed[2]["full"] is True


def test_quick_hop_excludes_current_active_server():
    with (
        mock.patch.object(runner, "get_servers_for_country", return_value=[]),
        mock.patch.object(
            runner,
            "live_server_inventory",
            return_value=["madrid-s402-i14", "madrid-s405-i03", "madrid-s406-i09"],
        ),
    ):
        cc, candidates = runner.select_native_candidates("ES", exclude_servers=["madrid-s402-i14"])
    assert cc == "ES"
    assert candidates[0] == "madrid-s405-i03.cg-dialup.net"
    assert "madrid-s402-i14.cg-dialup.net" not in candidates


def test_hedged_addkey_races_second_candidate_when_first_is_slow():
    calls = []

    def fake_api_get(url, params, token, secret, timeout=None, deadline=None):
        calls.append(url)
        if "slow" in url:
            time.sleep(0.5)
            return runner.HttpResponse(503, {}, b"{}")
        body = json.dumps({"status": "OK", "server_key": SAMPLE_PUB, "peer_ip": "10.2.0.5"}).encode()
        return runner.HttpResponse(200, {}, body)

    with mock.patch.object(runner, "api_get", side_effect=fake_api_get):
        started = time.monotonic()
        data, host = runner.exchange_wireguard_key(
            ["slow-s401-i01.cg-dialup.net", "fast-s402-i02.cg-dialup.net"],
            SAMPLE_PUB,
            "tok",
            "sec",
            "ES",
            time.monotonic() + 5,
        )
    assert host == "fast-s402-i02.cg-dialup.net"
    assert data["status"] == "OK"
    assert len(calls) == 2
    assert time.monotonic() - started < 0.8


@pytest.mark.parametrize("status", [200, 429, 503])
def test_invalid_or_failed_provider_response_does_not_offer_teardown(status):
    with mock.patch.object(runner, "api_get", return_value=runner.HttpResponse(status, {}, b"{}")):
        with pytest.raises(RuntimeError) as failure:
            runner.exchange_wireguard_key(
                ["lisbon-s401-i01.cg-dialup.net"], SAMPLE_PUB, "tok", "sec", "PT", time.monotonic() + 5
            )
    assert type(failure.value) is RuntimeError


@pytest.mark.parametrize("second_status", [200, 403, 503])
def test_a_refusal_is_reported_only_when_no_server_accepts(second_status):
    second_started = threading.Event()
    hosts = [f"lisbon-s401-i{i}.cg-dialup.net" for i in range(1, 3)]

    def reply(url, *args, **kwargs):
        if hosts[0] in url:
            assert second_started.wait(2)
            return runner.HttpResponse(401, {}, b"{}")
        second_started.set()
        time.sleep(0.05)
        body = json.dumps({"status": "OK", "server_key": SAMPLE_PUB}).encode()
        return runner.HttpResponse(second_status, {}, body)

    with mock.patch.object(runner, "api_get", side_effect=reply) as exchange:
        args = hosts, SAMPLE_PUB, "tok", "sec", "PT", time.monotonic() + 5
        if second_status == 200:
            assert runner.exchange_wireguard_key(*args)[1] == hosts[1]
        else:
            with pytest.raises(runner.KeyExchangeRejected, match="Link account"):
                runner.exchange_wireguard_key(*args)
        assert exchange.call_count == 2


@pytest.mark.parametrize("accepted", [2, 3, 4])
def test_servers_that_refuse_the_account_do_not_hide_one_that_accepts_it(accepted):
    hosts = [f"madrid-s40{i}-i01.cg-dialup.net" for i in range(1, 5)]

    def reply(url, *args, **kwargs):
        body = json.dumps({"status": "OK", "server_key": SAMPLE_PUB}).encode()
        return runner.HttpResponse(200 if hosts[accepted - 1] in url else 401, {}, body)

    with mock.patch.object(runner, "api_get", side_effect=reply) as exchange:
        _, host = runner.exchange_wireguard_key(hosts, SAMPLE_PUB, "tok", "sec", "ES", time.monotonic() + 5)
    assert (host, exchange.call_count) == (hosts[accepted - 1], accepted)


@pytest.mark.parametrize("condition", ["tunnel", "outside", "competing", "foreign", "empty"])
def test_global_dns_requires_all_default_resolvers_on_tunnel(condition):
    servers = [{"address": [192, 0, 2, i]} for i in (1, 2)]
    status = [
        {
            "resolvConfMode": "foreign" if condition == "foreign" else "stub",
            "servers": [] if condition == "empty" else servers,
        },
        {"ifindex": 2, "defaultRoute": condition == "competing", "searchDomains": [{"name": "internal"}]},
    ]

    def run(cmd, **kwargs):
        if "resolvectl" in cmd[0]:
            body = json.dumps(status) if "--json=short" in cmd else "Link 5 (cyberghost)"
        else:
            outside = condition == "outside" and cmd[-1] == "192.0.2.2"
            body = json.dumps([{"dev": "wlan0" if outside else "cyberghost"}])
        return subprocess.CompletedProcess(cmd, 0, body, "")

    with (
        mock.patch.object(runner, "system_binary", side_effect=lambda name: f"/usr/bin/{name}"),
        mock.patch.object(runner, "run_bounded", side_effect=run),
    ):
        audit = runner.run_integrity_audit()
    assert audit["dns"]["ok"] is (condition == "tunnel")
    if condition == "tunnel":
        assert audit["dns"]["mode"] == "global"


def test_integrity_audit_verifies_all_four_pillars():
    def fake_run(cmd, **kwargs):
        if "-6" in cmd:
            return subprocess.CompletedProcess(cmd, 0, '[{"dev":"cyberghost"}]', "")
        if "route" in cmd:
            return subprocess.CompletedProcess(cmd, 0, '[{"dev":"cyberghost"}]', "")
        if "resolvectl" in cmd[0]:
            return subprocess.CompletedProcess(
                cmd,
                0,
                "Link 5 (cyberghost)\nCurrent DNS Server: 10.0.0.243\nDNS Domain: ~.\n",
                "",
            )
        raise AssertionError(cmd)

    with (
        mock.patch.object(runner, "system_binary", side_effect=lambda name: f"/usr/bin/{name}"),
        mock.patch.object(runner, "run_bounded", side_effect=fake_run),
    ):
        audit = runner.run_integrity_audit(
            expected_country="ES",
            cached_ip_info={"ip": "185.220.101.42", "country": "ES", "city": "Madrid"},
            fetch_ip=False,
        )
    assert audit["ok"] is True
    assert audit["route"]["ok"] is True
    assert audit["ipv6"]["ok"] is True
    assert audit["dns"]["ok"] is True
    assert audit["exit"]["checked"] is True
    assert audit["exit"]["ok"] is True
    assert audit["exit"]["country"] == "ES"


@pytest.mark.parametrize("route", ['[{"dev":"wlan0"}]', "", None])
def test_integrity_audit_only_passes_vpn_dns_it_saw_inside_the_tunnel(route):
    def run(cmd, **kwargs):
        result = _fake_tunnel_local_run(cmd, **kwargs)
        if cmd[-1] == "10.0.0.243":
            if route is None:
                raise subprocess.TimeoutExpired(cmd, 3)
            result.stdout = route
        return result

    with (
        mock.patch.object(runner, "system_binary", side_effect=lambda name: f"/usr/bin/{name}"),
        mock.patch.object(runner, "run_bounded", side_effect=run),
    ):
        audit = runner.run_integrity_audit()
    assert audit["dns"] == {"ok": False, "server": "10.0.0.243", "mode": "link"}
    assert audit["ok"] is False


def _fake_tunnel_local_run(cmd, **kwargs):
    if "-6" in cmd:
        return subprocess.CompletedProcess(cmd, 0, '[{"dev":"cyberghost"}]', "")
    if "route" in cmd:
        return subprocess.CompletedProcess(cmd, 0, '[{"dev":"cyberghost"}]', "")
    if "resolvectl" in cmd[0]:
        return subprocess.CompletedProcess(
            cmd,
            0,
            "Link 5 (cyberghost)\nCurrent DNS Server: 10.0.0.243\nDNS Domain: ~.\n",
            "",
        )
    raise AssertionError(cmd)


def test_integrity_audit_empty_cache_stays_local_even_with_fetch_ip_true():
    with (
        mock.patch.object(runner, "system_binary", side_effect=lambda name: f"/usr/bin/{name}"),
        mock.patch.object(runner, "run_bounded", side_effect=_fake_tunnel_local_run),
        mock.patch.object(runner, "fetch_public_ip_info") as fetch_mock,
    ):
        audit = runner.run_integrity_audit(expected_country="ES", cached_ip_info=None, fetch_ip=True)
    fetch_mock.assert_not_called()
    assert audit["ok"] is True
    assert audit["exit"]["checked"] is False
    assert audit["exit"]["ok"] is False
    assert audit["exit"]["country"] == ""
    assert audit["exit"]["ip"] == ""


def test_integrity_audit_ipify_without_country_keeps_country_check_pending():
    with (
        mock.patch.object(runner, "system_binary", side_effect=lambda name: f"/usr/bin/{name}"),
        mock.patch.object(runner, "run_bounded", side_effect=_fake_tunnel_local_run),
        mock.patch.object(runner, "fetch_public_ip_info") as fetch_mock,
    ):
        audit = runner.run_integrity_audit(
            expected_country="ES",
            cached_ip_info={"ip": "185.220.101.42", "country": "", "city": "", "org": "", "source": "ipify"},
            fetch_ip=False,
        )
    fetch_mock.assert_not_called()
    assert audit["ok"] is True
    assert audit["exit"]["checked"] is False
    assert audit["exit"]["ok"] is False
    assert audit["exit"]["ip"] == "185.220.101.42"
    assert audit["exit"]["country"] == ""


def test_integrity_audit_country_mismatch_marks_checked_and_fails():
    with (
        mock.patch.object(runner, "system_binary", side_effect=lambda name: f"/usr/bin/{name}"),
        mock.patch.object(runner, "run_bounded", side_effect=_fake_tunnel_local_run),
    ):
        audit = runner.run_integrity_audit(
            expected_country="ES",
            cached_ip_info={"ip": "185.220.101.42", "country": "PT", "city": "Lisbon"},
            fetch_ip=False,
        )
    assert audit["ok"] is False
    assert audit["exit"]["checked"] is True
    assert audit["exit"]["ok"] is False
    assert audit["exit"]["country"] == "PT"


def test_daemon_unexpected_drop_with_panel_closed_never_fetches_ip_and_clears_cache():
    import io

    import cyberghost_daemon as daemon_mod

    out = io.StringIO()
    daemon = daemon_mod.CyberGhostDaemon(stdin_stream=io.StringIO(), stdout_stream=out, enable_gdbus=False)
    daemon._panel_open = False
    daemon._connected = True
    daemon._active_country = "ES"
    daemon._cached_ip_info = {"ip": "185.220.101.42", "country": "ES"}
    daemon._last_audit = {"ok": True}
    initial_gen = daemon._session_gen

    with (
        mock.patch.object(daemon_mod, "status_dict", return_value={"connected": False, "backend": None, "state": ""}),
        mock.patch.object(daemon_mod, "active_wifi_ssid", return_value=""),
        mock.patch.object(daemon_mod, "fetch_public_ip_info") as fetch_mock,
    ):
        payload = daemon._reconcile_status(trigger="gdbus")

    fetch_mock.assert_not_called()
    assert payload["unexpected_drop"] is True
    assert daemon._connected is False
    assert daemon._cached_ip_info is None
    assert daemon._last_audit is None
    assert daemon._session_gen == initial_gen + 1

    events = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
    ip_events = [e for e in events if e.get("event") == "ip_info"]
    assert len(ip_events) == 1
    assert ip_events[0]["cleared"] is True
    assert ip_events[0]["ip"] == ""
    assert ip_events[0]["generation"] == daemon._session_gen


def test_daemon_disconnect_logout_and_connect_invalidate_generation_without_external_ip_fetch():
    import io
    import threading

    import cyberghost_daemon as daemon_mod

    def wait_for_reply(buf: io.StringIO, req_id: int) -> dict:
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            for line in buf.getvalue().splitlines():
                if not line.strip():
                    continue
                msg = json.loads(line)
                if msg.get("type") == "response" and msg.get("id") == req_id:
                    return msg
            time.sleep(0.01)
        raise AssertionError(f"Timed out waiting for reply id={req_id}")

    out = io.StringIO()
    daemon = daemon_mod.CyberGhostDaemon(stdin_stream=io.StringIO(), stdout_stream=out, enable_gdbus=False)
    daemon._connected = True
    daemon._cached_ip_info = {"ip": "185.220.101.42", "country": "ES"}
    gen0 = daemon._session_gen

    with (
        mock.patch.object(daemon_mod, "fetch_public_ip_info") as fetch_mock,
        mock.patch.object(daemon_mod, "disconnect", return_value={"backend": "networkmanager", "connected": False}),
        mock.patch.object(daemon_mod, "logout", return_value={"logged_out": True}),
        mock.patch.object(
            daemon_mod,
            "connect",
            return_value={"backend": "networkmanager", "country": "PT", "server": "lisbon-s1.cg-dialup.net"},
        ),
        mock.patch.object(daemon_mod, "check_dict", return_value={"nm": True, "credentials": False}),
        mock.patch.object(daemon_mod, "clear_memory_caches"),
        mock.patch.object(daemon_mod, "active_wifi_ssid", return_value=""),
        mock.patch.object(
            daemon_mod,
            "run_integrity_audit",
            return_value={"ok": True, "exit": {"ok": False, "checked": False, "country": "", "ip": ""}},
        ),
        mock.patch.object(daemon_mod, "status_dict", return_value={"connected": False, "backend": None, "state": ""}),
    ):
        # 1. Explicit disconnect invalidates generation even before _reconcile_status
        daemon.handle_command({"id": 10, "op": "disconnect"})
        assert wait_for_reply(out, 10)["ok"] is True
        gen_after_disconnect = daemon._session_gen
        assert gen_after_disconnect > gen0
        assert daemon._cached_ip_info is None

        # 2. Explicit logout invalidates generation even when already disconnected
        daemon._cached_ip_info = {"ip": "198.51.100.7", "country": "PT"}
        daemon.handle_command({"id": 11, "op": "logout"})
        assert wait_for_reply(out, 11)["ok"] is True
        gen_after_logout = daemon._session_gen
        assert gen_after_logout > gen_after_disconnect
        assert daemon._cached_ip_info is None

    with (
        mock.patch.object(daemon_mod, "fetch_public_ip_info") as fetch_mock2,
        mock.patch.object(
            daemon_mod,
            "connect",
            return_value={"backend": "networkmanager", "country": "PT", "server": "lisbon-s1.cg-dialup.net"},
        ),
        mock.patch.object(daemon_mod, "active_wifi_ssid", return_value=""),
        mock.patch.object(
            daemon_mod,
            "run_integrity_audit",
            return_value={"ok": True, "exit": {"ok": False, "checked": False, "country": "", "ip": ""}},
        ),
        mock.patch.object(
            daemon_mod,
            "status_dict",
            return_value={"connected": True, "backend": "networkmanager", "state": "activated"},
        ),
    ):
        # 3. Connect and rotate invalidate generation and never trigger external IP lookup
        daemon.handle_command({"id": 12, "op": "connect", "country": "PT"})
        assert wait_for_reply(out, 12)["ok"] is True
        gen_after_connect = daemon._session_gen
        assert gen_after_connect > gen_after_logout

        daemon._cached_ip_info = {"ip": "185.220.101.42", "country": "PT"}
        daemon.handle_command({"id": 13, "op": "connect", "country": "PT", "rotate": True})
        assert wait_for_reply(out, 13)["ok"] is True
        assert daemon._session_gen > gen_after_connect
        assert daemon._cached_ip_info is None
        fetch_mock2.assert_not_called()

    fetch_mock.assert_not_called()
    # Drain background threads spawned by local audit
    for t in list(threading.enumerate()):
        if t is not threading.current_thread() and t.daemon:
            t.join(timeout=0.5)


def test_daemon_ip_info_consent_and_stale_discard_on_tunnel_drop():
    import io
    import threading

    import cyberghost_daemon as daemon_mod

    def wait_for_reply(buf: io.StringIO, req_id: int) -> dict:
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            for line in buf.getvalue().splitlines():
                if not line.strip():
                    continue
                msg = json.loads(line)
                if msg.get("type") == "response" and msg.get("id") == req_id:
                    return msg
            time.sleep(0.01)
        raise AssertionError(f"Timed out waiting for reply id={req_id}")

    out = io.StringIO()
    daemon = daemon_mod.CyberGhostDaemon(stdin_stream=io.StringIO(), stdout_stream=out, enable_gdbus=False)

    # 1. Off-tunnel ip_info without explicit allowOffTunnel=True must be rejected without network calls
    with (
        mock.patch.object(daemon_mod, "status_dict", return_value={"connected": False, "backend": None, "state": ""}),
        mock.patch.object(daemon_mod, "active_wifi_ssid", return_value=""),
        mock.patch.object(daemon_mod, "fetch_public_ip_info") as fetch_mock,
    ):
        daemon.handle_command({"id": 20, "op": "ip_info"})
        r20 = wait_for_reply(out, 20)
        assert r20["ok"] is False
        assert r20["code"] == "off_tunnel_consent_required"

        daemon.handle_command({"id": 21, "op": "ip_info", "allowOffTunnel": "yes"})
        r21 = wait_for_reply(out, 21)
        assert r21["ok"] is False
        assert r21["code"] == "off_tunnel_consent_required"
        fetch_mock.assert_not_called()

    # 2. Off-tunnel ip_info WITH explicit allowOffTunnel=True succeeds
    with (
        mock.patch.object(daemon_mod, "status_dict", return_value={"connected": False, "backend": None, "state": ""}),
        mock.patch.object(daemon_mod, "active_wifi_ssid", return_value=""),
        mock.patch.object(
            daemon_mod,
            "fetch_public_ip_info",
            return_value={"ip": "198.51.100.7", "country": "PT", "city": "Lisbon", "org": "ISP", "source": "ipwho.is"},
        ),
    ):
        daemon.handle_command({"id": 22, "op": "ip_info", "allowOffTunnel": True})
        r22 = wait_for_reply(out, 22)
        assert r22["ok"] is True
        assert r22["ip_info"]["ip"] == "198.51.100.7"

    # 3. integrity_audit with fetchIp=True stays strictly local
    import cyberghost.networkmanager as nm_mod

    with (
        mock.patch.object(daemon_mod, "fetch_public_ip_info") as fetch_mock,
        mock.patch.object(nm_mod, "fetch_public_ip_info") as nm_fetch_mock,
        mock.patch.object(nm_mod, "system_binary", side_effect=lambda name: f"/usr/bin/{name}"),
        mock.patch.object(nm_mod, "run_bounded", side_effect=_fake_tunnel_local_run),
    ):
        daemon._cached_ip_info = None
        daemon.handle_command({"id": 23, "op": "integrity_audit", "expectedCountry": "ES", "fetchIp": True})
        r23 = wait_for_reply(out, 23)
        assert r23["ok"] is True
        assert r23["audit"]["exit"]["checked"] is False
        fetch_mock.assert_not_called()
        nm_fetch_mock.assert_not_called()

    # 4. In-flight ip_info started while connected must be discarded if tunnel drops mid-lookup
    out2 = io.StringIO()
    daemon2 = daemon_mod.CyberGhostDaemon(stdin_stream=io.StringIO(), stdout_stream=out2, enable_gdbus=False)
    daemon2._connected = True
    daemon2._active_country = "ES"
    started = threading.Event()
    release = threading.Event()
    live_state = {"connected": True}
    seen_bind_interfaces: list[str | None] = []

    def slow_fetch(timeout=5.0, *, bind_interface=None):
        seen_bind_interfaces.append(bind_interface)
        started.set()
        release.wait(timeout=3.0)
        return {"ip": "185.220.101.42", "country": "ES", "city": "Madrid", "org": "M247", "source": "ipwho.is"}

    with (
        mock.patch.object(
            daemon_mod,
            "status_dict",
            side_effect=lambda: {
                "connected": live_state["connected"],
                "backend": "networkmanager" if live_state["connected"] else None,
                "state": "activated" if live_state["connected"] else "",
                "interface": "cyberghost" if live_state["connected"] else None,
            },
        ),
        mock.patch.object(
            daemon_mod,
            "run_integrity_audit",
            return_value={
                "ok": True,
                "route": {"ok": True, "dev": "cyberghost"},
                "ipv6": {"ok": True, "dev": "cyberghost"},
                "dns": {"ok": True, "server": "194.187.251.67"},
                "exit": {"ok": False, "checked": False, "country": "", "expected": "ES", "ip": ""},
            },
        ),
        mock.patch.object(daemon_mod, "active_wifi_ssid", return_value=""),
        mock.patch.object(daemon_mod, "fetch_public_ip_info", side_effect=slow_fetch),
    ):
        daemon2.handle_command({"id": 24, "op": "ip_info"})
        assert started.wait(timeout=2.0)
        assert seen_bind_interfaces == ["cyberghost"]
        # Simulate unexpected tunnel drop while lookup is still in flight
        live_state["connected"] = False
        daemon2._reconcile_status(trigger="gdbus")
        release.set()

        r24 = wait_for_reply(out2, 24)
        assert r24["ok"] is False
        assert r24["code"] == "stale_session"
        assert daemon2._cached_ip_info is None

    events2 = [json.loads(line) for line in out2.getvalue().splitlines() if line.strip()]
    non_cleared_ip = [e for e in events2 if e.get("event") == "ip_info" and not e.get("cleared")]
    assert non_cleared_ip == []


def test_fetch_public_ip_info_binds_both_providers_and_fails_closed():
    import pytest

    import cyberghost.http_pool as pool_mod
    import cyberghost.networkmanager as nm_mod

    calls: list[dict] = []

    def fake_request(method, url, **kwargs):
        calls.append({"method": method, "url": url, **kwargs})
        if "ipwho.is" in url:
            raise pool_mod.HttpTimeoutError("primary timed out")
        return pool_mod.HttpResponse(
            status_code=200,
            headers={},
            _cyberghost_body=b'{"ip":"185.220.101.42"}',
        )

    fake_pool = mock.MagicMock()
    fake_pool.request.side_effect = fake_request

    with (
        mock.patch.object(nm_mod, "probe_interface_bind") as probe_mock,
        mock.patch.object(nm_mod, "default_pool", return_value=fake_pool),
    ):
        info = nm_mod.fetch_public_ip_info(timeout=5.0, bind_interface="cyberghost")

    assert info == {"ip": "185.220.101.42", "city": "", "country": "", "org": "", "source": "ipify"}
    probe_mock.assert_called_once_with("cyberghost")
    assert len(calls) == 2
    assert all(c["bind_interface"] == "cyberghost" for c in calls)
    assert all(c["ipv4_only"] is True for c in calls)
    assert all(c["reuse"] is False for c in calls)

    # InterfaceBindError from probe or primary request must fail closed without calling ipify fallback
    calls.clear()
    fake_pool.request.reset_mock()
    fake_pool.request.side_effect = pool_mod.InterfaceBindError("EPERM")
    with (
        mock.patch.object(nm_mod, "probe_interface_bind"),
        mock.patch.object(nm_mod, "default_pool", return_value=fake_pool),
        pytest.raises(pool_mod.InterfaceBindError),
    ):
        nm_mod.fetch_public_ip_info(timeout=5.0, bind_interface="cyberghost")
    assert fake_pool.request.call_count == 1


def test_pinned_https_connection_enforces_so_bindtodevice_before_dns():
    import socket

    import pytest

    import cyberghost.http_pool as pool_mod

    # 1. EPERM during SO_BINDTODEVICE probe fails closed BEFORE any DNS getaddrinfo call
    failing_sock = mock.MagicMock()
    failing_sock.setsockopt.side_effect = PermissionError(1, "Operation not permitted")
    with (
        mock.patch.object(socket, "socket", return_value=failing_sock),
        mock.patch.object(socket, "getaddrinfo") as dns_mock,
        pytest.raises(pool_mod.InterfaceBindError),
    ):
        conn = pool_mod.PinnedHTTPSConnection("ipwho.is", 443, bind_interface="cyberghost", ipv4_only=True)
        conn._create_socket("ipwho.is")
    dns_mock.assert_not_called()
    failing_sock.close.assert_called_once()

    # 2. Successful SO_BINDTODEVICE binds socket to cyberghost over AF_INET before connect()
    probe_sock = mock.MagicMock()
    dial_sock = mock.MagicMock()
    with (
        mock.patch.object(socket, "socket", side_effect=[probe_sock, dial_sock]),
        mock.patch.object(
            socket,
            "getaddrinfo",
            return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("203.0.113.5", 443))],
        ) as dns_mock,
    ):
        conn = pool_mod.PinnedHTTPSConnection("ipwho.is", 443, bind_interface="cyberghost", ipv4_only=True)
        sock = conn._create_socket("ipwho.is")

    assert sock is dial_sock
    dns_mock.assert_called_once_with("ipwho.is", 443, socket.AF_INET, socket.SOCK_STREAM)
    so_bind = socket.SO_BINDTODEVICE
    probe_sock.setsockopt.assert_called_once_with(socket.SOL_SOCKET, so_bind, b"cyberghost\0")
    dial_sock.setsockopt.assert_called_once_with(socket.SOL_SOCKET, so_bind, b"cyberghost\0")
    dial_sock.connect.assert_called_once_with(("203.0.113.5", 443))


def test_daemon_ip_info_requires_route_check_and_interface_bind_when_connected():
    import io

    import cyberghost.http_pool as pool_mod
    import cyberghost_daemon as daemon_mod

    def wait_for_reply(buf: io.StringIO, req_id: int) -> dict:
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            for line in buf.getvalue().splitlines():
                if not line.strip():
                    continue
                msg = json.loads(line)
                if msg.get("type") == "response" and msg.get("id") == req_id:
                    return msg
            time.sleep(0.01)
        raise AssertionError(f"Timed out waiting for reply id={req_id}")

    connected_status = {
        "connected": True,
        "backend": "networkmanager",
        "state": "activated",
        "interface": "cyberghost",
    }
    failing_route_audit = {
        "ok": False,
        "route": {"ok": False, "dev": "wlan0"},
        "ipv6": {"ok": True, "dev": "blocked"},
        "dns": {"ok": True, "server": "194.187.251.67"},
        "exit": {"ok": False, "checked": False, "country": "", "expected": "ES", "ip": ""},
    }
    passing_audit = {
        "ok": True,
        "route": {"ok": True, "dev": "cyberghost"},
        "ipv6": {"ok": True, "dev": "cyberghost"},
        "dns": {"ok": True, "server": "194.187.251.67"},
        "exit": {"ok": False, "checked": False, "country": "", "expected": "ES", "ip": ""},
    }

    out = io.StringIO()
    daemon = daemon_mod.CyberGhostDaemon(stdin_stream=io.StringIO(), stdout_stream=out, enable_gdbus=False)
    daemon._connected = True
    daemon._active_country = "ES"

    # 1. NM reports connected, but route check fails -> must require off-tunnel consent with zero network calls
    with (
        mock.patch.object(daemon_mod, "status_dict", return_value=connected_status),
        mock.patch.object(daemon_mod, "run_integrity_audit", return_value=failing_route_audit),
        mock.patch.object(daemon_mod, "fetch_public_ip_info") as fetch_mock,
    ):
        daemon.handle_command({"id": 30, "op": "ip_info"})
        r30 = wait_for_reply(out, 30)
        assert r30["ok"] is False
        assert r30["code"] == "off_tunnel_consent_required"
        fetch_mock.assert_not_called()

    # 2. NM reports connected and route passes, but SO_BINDTODEVICE cannot be enforced -> require consent
    with (
        mock.patch.object(daemon_mod, "status_dict", return_value=connected_status),
        mock.patch.object(daemon_mod, "run_integrity_audit", return_value=passing_audit),
        mock.patch.object(
            daemon_mod,
            "fetch_public_ip_info",
            side_effect=pool_mod.InterfaceBindError("EPERM"),
        ) as fetch_mock,
    ):
        daemon.handle_command({"id": 31, "op": "ip_info"})
        r31 = wait_for_reply(out, 31)
        assert r31["ok"] is False
        assert r31["code"] == "off_tunnel_consent_required"
        fetch_mock.assert_called_once_with(timeout=5.0, bind_interface="cyberghost")

    # 3. NM reports connected and route fails, WITH explicit allowOffTunnel=True -> allowed without interface bind
    with (
        mock.patch.object(daemon_mod, "status_dict", return_value=connected_status),
        mock.patch.object(daemon_mod, "run_integrity_audit", return_value=failing_route_audit),
        mock.patch.object(
            daemon_mod,
            "fetch_public_ip_info",
            return_value={"ip": "198.51.100.7", "country": "PT", "city": "Lisbon", "org": "ISP", "source": "ipwho.is"},
        ) as fetch_mock,
    ):
        daemon.handle_command({"id": 32, "op": "ip_info", "allowOffTunnel": True})
        r32 = wait_for_reply(out, 32)
        assert r32["ok"] is True
        assert r32["ip_info"]["ip"] == "198.51.100.7"
        fetch_mock.assert_called_once_with(timeout=5.0, bind_interface=None)


def test_probe_favorite_countries_caps_to_seven_and_returns_rtt_ms():
    def fake_probe(host, port=1337, timeout=1.5):
        if host.startswith("madrid-"):
            return host, 0.018
        if host.startswith("lisbon-"):
            return host, 0.012
        return host, None

    with (
        mock.patch.object(runner, "known_servers", return_value=None),
        mock.patch.object(runner, "_probe_endpoint", side_effect=fake_probe),
    ):
        rtts = runner.probe_favorite_countries(["ES", "PT", "DE", "NL", "CH", "RO", "GB", "US", "JP"], budget=1.5)
    assert rtts["ES"]["rtt_ms"] == 18
    assert rtts["PT"]["rtt_ms"] == 12
    assert "US" not in rtts and "JP" not in rtts


def test_ndjson_daemon_handles_commands_and_exits_cleanly():
    proc = subprocess.run(  # noqa: S603
        [sys.executable, "-I", str(ROOT / "cyberghost_daemon.py")],
        input='{"id":1,"op":"set_ui_state","panelOpen":true}\n{"id":2,"op":"onboarding_check"}\n{"id":3,"op":"shutdown"}\n',
        text=True,
        capture_output=True,
        timeout=5,
        check=True,
    )
    messages = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    responses = {m["id"]: m for m in messages if m.get("type") == "response"}
    assert responses[1]["ok"] is True and responses[1]["panelOpen"] is True
    assert responses[2]["ok"] is True and responses[2]["onboarding"]["requests"] is True
    assert responses[3]["ok"] is True and responses[3]["op"] == "shutdown"

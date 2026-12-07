"""v2.0 feature tests: split-tunnel DNS exception, integrity audit, hedged addKey, RTT, daemon."""

import json
import subprocess
import sys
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
    assert "priority 5265 to 100.64.0.0/10 table 52" in pairs["ipv4.routing-rules"]


def test_dns_presets_resolve_and_bind_exclusively():
    assert runner.resolve_dns_servers({}, "quad9") == "9.9.9.9, 149.112.112.112"
    assert runner.resolve_dns_servers({}, "mullvad") == "194.242.2.4"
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
    assert audit["exit"]["ok"] is True
    assert audit["exit"]["country"] == "ES"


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

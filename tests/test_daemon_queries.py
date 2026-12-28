"""Slow NetworkManager reads must not hold up the daemon's command loop."""

import io
import json
import subprocess
import sys
import threading
import time
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parent.parent


def wait_until(condition, timeout=3.0):
    limit = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < limit, "Timed out"
        time.sleep(0.005)


@pytest.fixture
def service(monkeypatch):
    import cyberghost_daemon as daemon

    out = io.StringIO()
    instance = daemon.CyberGhostDaemon(stdout_stream=out, enable_gdbus=False)
    instance.replies = lambda: [json.loads(line) for line in out.getvalue().splitlines()]
    instance.reply = lambda req: next((msg for msg in instance.replies() if msg.get("id") == req), None)
    monkeypatch.setattr(daemon, "active_wifi_ssid", lambda: "Home")
    monkeypatch.setattr(daemon, "status_dict", lambda: {"connected": False, "state": ""})
    monkeypatch.setattr(daemon, "check_dict", lambda: {"ready": True})
    return daemon, instance


@pytest.mark.parametrize("op,slow", [("status", "status_dict"), ("onboarding_check", "check_dict")])
def test_a_stalled_read_does_not_block_cancel(service, monkeypatch, op, slow):
    daemon, instance = service
    release = threading.Event()
    monkeypatch.setattr(daemon, slow, lambda: release.wait(3) and {"connected": False, "state": ""})
    instance.handle_command({"id": 1, "op": op})
    started = time.monotonic()
    instance.handle_command({"id": 2, "op": "cancel_connect", "request": 9})
    assert instance.reply(2) and time.monotonic() - started < 0.5
    assert instance.reply(1) is None
    release.set()
    wait_until(lambda: instance.reply(1))
    assert instance.reply(1)["ok"]


def test_a_failed_read_is_reported(service, monkeypatch):
    daemon, instance = service
    monkeypatch.setattr(daemon, "check_dict", mock.Mock(side_effect=RuntimeError("nmcli is missing")))
    instance.handle_command({"id": 1, "op": "onboarding_check"})
    wait_until(lambda: instance.reply(1))
    assert not instance.reply(1)["ok"]
    assert "nmcli is missing" in instance.reply(1)["error"]


def test_status_snapshots_are_published_in_the_order_they_were_read(service, monkeypatch):
    daemon, instance = service
    reads = iter(range(1, 100))
    active = []

    def read():
        active.append(1)
        assert len(active) == 1, "two status reads overlapped"
        number = next(reads)
        time.sleep(0.02 if number == 1 else 0)
        active.pop()
        return {"connected": False, "state": str(number)}

    monkeypatch.setattr(daemon, "status_dict", read)
    for req in range(1, 6):
        instance.handle_command({"id": req, "op": "status"})
    wait_until(lambda: all(instance.reply(req) for req in range(1, 6)))
    states = [int(msg["state"]) for msg in instance.replies() if msg.get("event") == "status"]
    assert states == sorted(states)


def test_shutdown_still_answers_a_read_already_asked_for(service, monkeypatch):
    daemon, instance = service
    monkeypatch.setattr(daemon, "check_dict", lambda: time.sleep(0.1) or {"ready": True})
    instance.handle_command({"id": 1, "op": "onboarding_check"})
    assert not instance.handle_command({"id": 2, "op": "shutdown"})
    assert instance.reply(1)["ok"] and instance.reply(2)["ok"]


@pytest.mark.parametrize(
    "panel_open,connected,connecting,usable,fresh,expected",
    [
        (True, False, False, False, None, True),
        (False, False, False, False, None, False),
        (True, True, False, False, None, False),
        (True, False, True, False, None, False),
        (True, False, False, True, None, False),
        (True, False, False, False, [{"server": "x"}], False),
        (True, False, False, False, [], False),
    ],
)
def test_vendor_list_is_prepared_only_when_the_next_connect_needs_it(
    service, monkeypatch, panel_open, connected, connecting, usable, fresh, expected
):
    daemon, instance = service
    fetched = mock.Mock(return_value=[])
    monkeypatch.setattr(daemon, "get_servers_for_country", fetched)
    monkeypatch.setattr(daemon, "recent_servers", lambda cc: fresh)
    monkeypatch.setattr(daemon, "load_account", lambda path: {"jwt": "x"})
    monkeypatch.setattr(daemon, "session_usable", lambda jwt: usable)
    monkeypatch.setattr(daemon, "session_revoked", lambda jwt: False)
    monkeypatch.setattr(daemon, "known_country_inventory", lambda cc: {"country": cc, "servers": []})
    instance._panel_open = panel_open
    instance._connected = connected
    instance._connect_request = 5 if connecting else None
    before = threading.active_count()
    instance.handle_command({"id": 1, "op": "servers", "country": "DE"})
    wait_until(lambda: instance.reply(1) and threading.active_count() <= before)
    assert fetched.called is expected


def test_probe_workers_answer_while_the_daemon_waits_for_commands():
    """Forked workers used to deadlock on the stdin lock held by the command loop."""
    script = """
import os, threading, time
import cyberghost_daemon as daemon
import cyberghost.server_selection as selection
selection._probe_endpoint = lambda host, **kwargs: (host, 0.001)
def probe():
    time.sleep(0.2)
    os.write(1, f"PROBED {len(selection.reachable_endpoints(['a', 'b'], budget=2))}".encode())
    os._exit(0)
daemon.CyberGhostDaemon._start_gdbus_monitor = lambda self: None
daemon.CyberGhostDaemon._initial_sync = lambda self: threading.Thread(target=probe).start()
daemon.main()
"""
    child = subprocess.Popen(  # noqa: S603
        [sys.executable, "-c", script], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    )
    try:
        assert child.stdout.read().endswith("PROBED 2")  # stdin stays open, as in the panel
    finally:
        child.kill()
        child.communicate()


def test_a_restarted_daemon_knows_which_server_the_tunnel_uses(service, monkeypatch, isolated_home):
    from cyberghost.server_data import remember_last_good

    daemon, instance = service
    for country, server in (("ES", "madrid-s401-i01"), ("PT", "lisbon-s405-i01"), ("ES", "madrid-s401-i02")):
        remember_last_good(country, server)
    monkeypatch.setattr(daemon, "status_dict", lambda: {"connected": True, "state": "activated"})
    instance._reconcile_status(trigger="startup")
    status = next(msg for msg in instance.replies() if msg.get("event") == "status")
    assert (status["active_country"], status["active_server"]) == ("ES", "madrid-s401-i02")

"""Exercise the panel's switch protocol without NetworkManager or a real account."""

import io
import json
from contextlib import nullcontext
from unittest.mock import Mock

import pytest

ACTIVATION = "/org/freedesktop/NetworkManager/ActiveConnection/7"


@pytest.fixture
def panel(monkeypatch):
    # runner_support reloads the package during collection. Import the daemon afterwards.
    import cyberghost_daemon as daemon

    out = io.StringIO()
    service = daemon.CyberGhostDaemon(stdout_stream=out, enable_gdbus=False)
    service._connected = True
    service._active_country = "GB"
    monkeypatch.setattr(daemon, "lifecycle_lock", nullcontext)
    monkeypatch.setattr(daemon, "active_wifi_ssid", lambda: "")
    monkeypatch.setattr(daemon, "nm_activation_path", lambda: ACTIVATION)
    monkeypatch.setattr(daemon, "status_dict", lambda: {"connected": True, "state": "activated"})
    monkeypatch.setattr(daemon.threading.Thread, "start", lambda thread: thread.run())
    monkeypatch.setattr(service, "_run_local_audit", Mock())
    connect = Mock(side_effect=daemon.EndpointUnavailable("No reachable servers"))
    monkeypatch.setattr(daemon, "connect", connect)

    def send(request_id, op, **fields):
        service.handle_command({"id": request_id, "op": op, **fields})
        messages = [json.loads(line) for line in out.getvalue().splitlines()]
        (reply,) = [msg for msg in messages if msg.get("id") == request_id]
        return reply

    return service, connect, send


def test_confirmation_reuses_original_request_once(panel):
    service, connect, send = panel
    assert send(1, "connect", country="NL", city="Amsterdam")["code"] == "switch_confirmation"
    assert service._active_country == "GB"
    assert not connect.call_args.kwargs["_retry_activation"]
    assert not send(2, "retry_switch", request=99)["ok"]
    connect.side_effect = None
    connect.return_value = {"country": "NL"}
    assert send(3, "retry_switch", request=1, country="ES")["ok"]
    assert connect.call_args.kwargs["_retry_activation"] == ACTIVATION
    assert connect.call_args.kwargs["country_code"] == "NL"
    assert connect.call_args.kwargs["city"] == "Amsterdam"
    assert not send(4, "retry_switch", request=1)["ok"]
    assert connect.call_count == 2


def test_cancel_after_failure_revokes_offer(panel):
    _, connect, send = panel
    assert send(1, "connect", country="NL")["code"] == "switch_confirmation"
    assert send(2, "cancel_connect", request=1)["ok"]
    assert not send(3, "retry_switch", request=1)["ok"]
    assert connect.call_count == 1


def test_replacement_during_preparation_cannot_offer_retry(panel, monkeypatch):
    import cyberghost_daemon as daemon

    _, _, send = panel
    monkeypatch.setattr(daemon, "nm_activation_path", Mock(side_effect=[ACTIVATION, ACTIVATION + "1"]))
    assert not send(1, "connect", country="NL")["code"]
    assert not send(2, "retry_switch", request=1)["ok"]


def test_session_change_invalidates_offer(panel):
    service, connect, send = panel
    assert send(1, "connect", country="NL")["code"] == "switch_confirmation"
    with service._state_lock:
        service._invalidate_session_locked()
    assert not send(2, "retry_switch", request=1)["ok"]
    assert connect.call_count == 1


def test_auth_failure_does_not_offer_disconnect(panel):
    _, connect, send = panel
    connect.side_effect = RuntimeError("Authentication failed")
    assert send(1, "connect", country="NL")["code"] == ""
    assert not send(2, "retry_switch", request=1)["ok"]


def test_rejected_exchange_requires_a_tunnel_established_here_and_never_reprompts(panel):
    import cyberghost_daemon as daemon

    service, connect, send = panel
    connect.side_effect = daemon.KeyExchangeRejected("Authentication failed")
    assert not send(1, "connect", country="NL")["code"]
    service._active_server = "london-s401-i1"
    service._owned_activation = ACTIVATION
    assert send(2, "connect", country="NL")["code"] == "switch_rejected"
    assert not connect.call_args.kwargs["_retry_activation"]
    assert not send(3, "retry_switch", request=2)["code"]
    assert connect.call_args.kwargs["_retry_activation"] == ACTIVATION
    assert not send(4, "retry_switch", request=3)["ok"]


def test_cancel_targets_only_the_preparing_request(panel):
    service, connect, send = panel

    def prepare(**options):
        assert not send(2, "cancel_connect", request=99)["ok"]
        assert send(3, "cancel_connect", request=1)["ok"]
        options["_checkpoint"]("commit")
        pytest.fail("cancelled connection reached activation")

    connect.side_effect = prepare
    assert send(1, "connect", country="NL")["code"] == "cancelled"
    assert service._active_country == "GB"
    assert not send(4, "cancel_connect", request=1)["ok"]


def test_cancel_after_final_commit_is_rejected(panel):
    _, connect, send = panel

    def activate(**options):
        options["_checkpoint"]("commit")
        assert not send(2, "cancel_connect", request=1)["ok"]
        return {"country": "NL"}

    connect.side_effect = activate
    assert send(1, "connect", country="NL")["ok"]


def test_failed_retry_reconciles_disconnected_status_without_another_prompt(panel, monkeypatch):
    import cyberghost_daemon as daemon

    service, connect, send = panel
    assert send(1, "connect", country="NL")["code"] == "switch_confirmation"

    def retry(**options):
        options["_checkpoint"]("removing")
        monkeypatch.setattr(daemon, "status_dict", lambda: {"connected": False, "state": ""})
        options["_checkpoint"]("removed")
        assert not service._connected
        raise daemon.EndpointUnavailable("No reachable servers")

    connect.side_effect = retry
    reply = send(2, "retry_switch", request=1)
    assert not reply["ok"] and not reply["code"]
    assert not service._connected
    assert not send(3, "retry_switch", request=2)["ok"]


def test_inventory_reports_a_revocation_detected_during_refresh(panel, monkeypatch):
    import cyberghost_daemon as daemon

    _, _, send = panel
    refresh = Mock()
    monkeypatch.setattr(daemon, "load_account", lambda _: {"jwt": "synthetic"})
    monkeypatch.setattr(daemon, "known_country_inventory", lambda _: None)
    monkeypatch.setattr(daemon, "session_usable", lambda _: True)
    monkeypatch.setattr(daemon, "live_server_inventory", refresh)
    monkeypatch.setattr(daemon, "session_revoked", lambda jwt: jwt == "synthetic" and refresh.called)
    assert not send(1, "servers", country="PT")["inventory"]["session_revoked"]
    inventory = send(2, "servers", country="PT", refresh=True)["inventory"]
    assert inventory["session_revoked"] and inventory["relink_required"]

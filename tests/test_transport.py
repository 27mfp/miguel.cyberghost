"""Backend 100% stdlib transport & pinned TLS regression tests."""

import os
import sys
import time
from unittest import mock

import pytest
from runner_support import SAMPLE_PRIV, SAMPLE_PUB, load_runner

runner = load_runner()


def test_api_app_key_allows_safe_vendor_rotation_override():
    with mock.patch.dict(os.environ, {"CG_APP_KEY": "rotated-public-key"}, clear=False):
        assert runner.api_app_key() == "rotated-public-key"
    with mock.patch.dict(os.environ, {"CG_APP_KEY": "bad\nheader"}, clear=False):
        try:
            runner.api_app_key()
            raise AssertionError("Expected control characters to be rejected")
        except RuntimeError as exc:
            assert "application key" in str(exc)


def test_api_request_uses_stdlib_pool_with_headers_and_keepalive():
    response = runner.HttpResponse(status_code=200, headers={}, _cyberghost_body=b"{}")
    fake_pool = mock.Mock()
    fake_pool.request.return_value = response
    with mock.patch.object(runner, "default_pool", return_value=fake_pool):
        assert runner.api_request("POST", "/test", payload={"ok": True}) is response

    fake_pool.request.assert_called_once()
    call_args = fake_pool.request.call_args
    assert call_args.args[0] == "POST"
    assert call_args.args[1].startswith("https://")
    assert call_args.kwargs["json_payload"] == {"ok": True}
    assert call_args.kwargs["reuse"] is True


def test_zero_third_party_http_imports_in_runtime_code():
    from pathlib import Path

    root = Path(__file__).parents[1]
    py_files = [
        root / "cyberghost_runner.py",
        root / "cyberghost_daemon.py",
        *sorted((root / "cyberghost").glob("*.py")),
    ]
    for path in py_files:
        text = path.read_text(encoding="utf-8")
        assert "import requests" not in text, f"Found requests import in {path}"
        assert "import urllib3" not in text, f"Found urllib3 import in {path}"
        assert "from urllib3" not in text, f"Found urllib3 import in {path}"


def test_run_bounded_rejects_excessive_output():
    try:
        runner.run_bounded(
            [sys.executable, "-c", "print('x' * 256)"],
            timeout=5,
            max_output_bytes=64,
        )
        raise AssertionError("Expected output limit to terminate the command")
    except RuntimeError as exc:
        assert "output exceeded" in str(exc)


def test_native_api_runtime_errors_are_returned_without_traceback():
    account = {
        "token": "TOK",
        "secret": "SEC",
        "username": "",
        "path": "",
        "source": "native",
        "jwt": "",
        "user_id": "",
    }
    with (
        mock.patch.object(runner, "load_account", return_value=account),
        mock.patch.object(runner, "nm_available", return_value=True),
        mock.patch.object(runner, "legacy_tunnel_active", return_value=False),
        mock.patch.object(runner, "system_binary", side_effect=lambda name: "/usr/bin/" + name),
        mock.patch.object(runner, "reachable_endpoints", return_value=["lisbon-s401-i01.cg-dialup.net"]),
        mock.patch.object(runner, "generate_wireguard_keys", return_value=(SAMPLE_PRIV, SAMPLE_PUB)),
        mock.patch.object(runner, "get_servers_for_country", return_value=[]),
        mock.patch.object(runner, "api_get", side_effect=RuntimeError("TLS certificate hostname mismatch")),
    ):
        try:
            runner.connect("PT", "traffic")
            raise AssertionError("Expected the native API failure to be reported")
        except RuntimeError as exc:
            message = str(exc)
            assert "TLS certificate hostname mismatch" in message
            assert "Traceback" not in message


def test_dialup_tls_target_maps_hostname_and_preserves_request():
    addresses = [(runner.socket.AF_INET, runner.socket.SOCK_STREAM, 6, "", ("198.51.100.10", 1337))]
    with mock.patch.object(runner.socket, "getaddrinfo", return_value=addresses) as resolve:
        canonical, connect_host = runner.dialup_tls_target(
            "https://lisbon-s405-i19.cg-dialup.net:1337/addKey?pubkey=test"
        )

    assert canonical == "https://lisbon-rack405.nodes.gen4.ninja:1337/addKey?pubkey=test"
    assert connect_host == "198.51.100.10"
    resolve.assert_called_once_with("lisbon-s405-i19.cg-dialup.net", 1337, type=runner.socket.SOCK_STREAM)

    passthrough = "https://example.com/path"
    assert runner.dialup_tls_target(passthrough) == (passthrough, None)
    try:
        runner.dialup_tls_target("http://lisbon-s405-i19.cg-dialup.net:1337/addKey")
        raise AssertionError("Expected HTTPS-only endpoint validation")
    except RuntimeError as exc:
        assert "HTTPS" in str(exc)


def test_dialup_tls_target_reports_resolution_failure():
    with mock.patch.object(runner.socket, "getaddrinfo", side_effect=OSError("no DNS")):
        try:
            runner.dialup_tls_target("https://lisbon-s405-i19.cg-dialup.net:1337/addKey")
            raise AssertionError("Expected endpoint resolution failure")
        except RuntimeError as exc:
            assert "Could not resolve CyberGhost endpoint" in str(exc)


def test_dialup_tls_target_bounds_dns_resolution():
    def slow_resolution(*args, **kwargs):
        time.sleep(1)
        return []

    with mock.patch.object(runner.socket, "getaddrinfo", side_effect=slow_resolution):
        started = time.monotonic()
        try:
            runner.dialup_tls_target("https://lisbon-s405-i19.cg-dialup.net:1337/addKey", timeout=0.01)
            raise AssertionError("Expected DNS timeout")
        except RuntimeError as exc:
            assert "DNS timed out" in str(exc)
    assert time.monotonic() - started < 0.5


def test_mapped_https_get_pins_connect_host_and_sni_hostname():
    response = runner.HttpResponse(status_code=200, headers={}, _cyberghost_body=b'{"status":"OK"}')
    fake_pool = mock.Mock()
    fake_pool.request.return_value = response
    with mock.patch.object(
        runner,
        "dialup_tls_target",
        return_value=("https://lisbon-rack405.nodes.gen4.ninja:1337/addKey", "198.51.100.10"),
    ):
        assert (
            runner.mapped_https_get(
                "https://lisbon-s405-i19.cg-dialup.net:1337/addKey",
                params={"pubkey": "abc"},
                auth=("tok", "sec"),
                timeout=(1, 1),
                pool=fake_pool,
            )
            is response
        )

    fake_pool.request.assert_called_once()
    kwargs = fake_pool.request.call_args.kwargs
    assert fake_pool.request.call_args.args == ("GET", "https://lisbon-rack405.nodes.gen4.ninja:1337/addKey")
    assert kwargs["connect_host"] == "198.51.100.10"
    assert kwargs["reuse"] is False


def test_pinned_https_connection_wraps_with_canonical_server_hostname():
    fake_raw_sock = mock.Mock()
    fake_tls_sock = mock.Mock()
    fake_ctx = mock.Mock()
    fake_ctx.wrap_socket.return_value = fake_tls_sock
    conn = runner.PinnedHTTPSConnection(
        "lisbon-rack405.nodes.gen4.ninja",
        port=1337,
        connect_host="198.51.100.10",
        timeout=2.0,
        context=fake_ctx,
    )
    with mock.patch.object(runner.socket, "socket", return_value=fake_raw_sock):
        conn.connect()
    fake_raw_sock.settimeout.assert_called_once_with(2.0)
    fake_raw_sock.connect.assert_called_once_with(("198.51.100.10", 1337))
    fake_ctx.wrap_socket.assert_called_once_with(fake_raw_sock, server_hostname="lisbon-rack405.nodes.gen4.ninja")
    assert conn.sock is fake_tls_sock


def test_run_bounded_timeout_kills_child_and_does_not_block_on_stdin():
    try:
        runner.run_bounded(
            [sys.executable, "-c", "import time; time.sleep(10)"],
            timeout=0.1,
            input_data=b"x" * 32768,
        )
        raise AssertionError("Expected subprocess timeout")
    except runner.subprocess.TimeoutExpired:
        pass


@pytest.mark.parametrize("checkpoint", [None, lambda: None])
def test_run_bounded_timeout_after_child_closes_output_streams(checkpoint):
    started = time.monotonic()
    try:
        runner.run_bounded(
            [sys.executable, "-c", "import os,time; os.close(1); os.close(2); time.sleep(2)"],
            timeout=0.1,
            checkpoint=checkpoint,
        )
        raise AssertionError("Expected subprocess timeout after output streams closed")
    except runner.subprocess.TimeoutExpired:
        pass
    assert time.monotonic() - started < 1


def test_read_response_bounded_closes_and_limits_body():
    response = mock.Mock()
    response.headers = {}
    response.iter_content.return_value = [b"hello", b" world"]
    assert runner.read_response_bounded(response) == b"hello world"
    response.close.assert_called_once_with()

    oversized = mock.Mock()
    oversized.headers = {}
    oversized.iter_content.return_value = [b"12345", b"6"]
    try:
        runner.read_response_bounded(oversized, max_bytes=5)
        raise AssertionError("Expected response size failure")
    except RuntimeError as exc:
        assert "exceeds" in str(exc)
    oversized.close.assert_called_once_with()

    expired = mock.Mock()
    expired.headers = {}
    expired.iter_content.return_value = [b"late"]
    try:
        runner.read_response_bounded(expired, deadline=0)
        raise AssertionError("Expected HTTP deadline failure")
    except RuntimeError as exc:
        assert "timed out" in str(exc)
    expired.close.assert_called_once_with()


def test_ipv4_is_dialled_before_the_ipv6_the_tunnel_traps():
    import cyberghost.http_pool as http_pool

    v6 = (http_pool.socket.AF_INET6, 1, 6, "", ("2001:db8::1", 443, 0, 0))
    v4 = (http_pool.socket.AF_INET, 1, 6, "", ("198.51.100.10", 443))
    dialled = mock.Mock()
    with (
        mock.patch.object(http_pool.socket, "getaddrinfo", return_value=[v6, v4]),
        mock.patch.object(http_pool.socket, "socket", return_value=dialled),
    ):
        http_pool.PinnedHTTPSConnection("api.example", context=mock.Mock())._create_socket("api.example")
    dialled.connect.assert_called_once_with(("198.51.100.10", 443))


def test_pooled_connections_are_dropped_when_the_tunnel_changes(monkeypatch):
    import cyberghost.http_pool as http_pool

    index = ["7"]
    monkeypatch.setattr(http_pool, "_tunnel_index", lambda: index[0])
    pool = http_pool.KeepAliveHTTPSPool()
    kept = mock.Mock()
    pool._checkin(("api.example", 443, None), kept)
    pool._drop_stale_connections()
    kept.close.assert_not_called()
    index[0] = "8"  # switched country
    pool._drop_stale_connections()
    kept.close.assert_called_once()
    assert not pool._pool

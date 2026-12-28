"""Backend vendor regression tests."""

import sys
import time
from concurrent.futures import CancelledError
from unittest import mock

import pytest
from runner_support import load_runner

runner = load_runner()


@pytest.mark.parametrize("close_pipes", [True, False])
def test_cancel_stalled_vendor_inventory(close_pipes):
    real_run = runner.run_bounded
    script = "import time,os; " + ("os.close(1); os.close(2); " if close_pipes else "") + "time.sleep(5)"

    def stalled(argv, **kwargs):
        return real_run([sys.executable, "-c", script], **kwargs)

    checkpoint = mock.Mock(side_effect=[None, CancelledError()])
    with (
        mock.patch.object(runner, "system_binary", return_value="/usr/bin/cyberghostvpn"),
        mock.patch.object(runner, "run_bounded", side_effect=stalled),
        pytest.raises(CancelledError),
    ):
        start = time.monotonic()
        runner.select_native_candidates("PT", checkpoint=checkpoint)
    assert time.monotonic() - start < 1.5


@pytest.mark.parametrize(("switching", "budget"), [(True, 1), (False, 5)])
def test_optional_inventory_budget_during_switch(switching, budget):
    with (
        mock.patch.object(runner, "system_binary", return_value="/usr/bin/cyberghostvpn"),
        mock.patch.object(runner, "run_bounded", side_effect=runner.subprocess.TimeoutExpired("vendor", budget)) as run,
        mock.patch.object(runner, "live_server_inventory", return_value=None),
        mock.patch.object(runner, "reachable_endpoints", side_effect=lambda hosts, **kwargs: hosts[:1]),
    ):
        _, candidates = runner.select_native_candidates("PT", switching=switching)
    assert run.call_args.kwargs["timeout"] == budget
    assert len(candidates) == 1


def test_server_inventory_uses_real_city_instances_and_sorts_load():
    table = (
        "+-----+--------+-----------------+------+\n"
        "| No. |  City  |     Instance    | Load |\n"
        "+-----+--------+-----------------+------+\n"
        "|  1  | Lisbon | lisbon-s405-i01 | 51%  |\n"
        "|  2  | Lisbon | lisbon-s405-i19 | 18%  |\n"
        "+-----+--------+-----------------+------+\n"
    )
    completed = runner.subprocess.CompletedProcess([], 0, table, "")
    with mock.patch.object(runner, "system_binary", return_value="/usr/bin/cyberghostvpn"):
        with mock.patch.object(runner, "run_bounded", return_value=completed) as run_mock:
            servers = runner.get_servers_for_country("PT")

    assert servers == [
        {"city": "Lisbon", "instance": "lisbon-s405-i19", "server": "lisbon-s405-i19", "load": 18},
        {"city": "Lisbon", "instance": "lisbon-s405-i01", "server": "lisbon-s405-i01", "load": 51},
    ]
    command = run_mock.call_args.args[0]
    assert command[-2:] == ["--city", "lisbon"]


def test_cli_crash_reports_account_recovery_instead_of_bootloader_footer():
    error = (
        "Traceback (most recent call last):\n"
        '  File "libs/config.py", line 96, in getConfig\n'
        'Exception: The key "password" does not exist in section "account"!\n'
        "[461047] Failed to execute script 'cyberghostvpn' due to unhandled exception!\n"
    )
    message = runner.clean_command_error(error)
    assert "Link your account" in message
    assert "461047" not in message
    assert "Traceback" not in message


def test_cli_crash_footer_preserves_underlying_error():
    assert (
        runner.clean_command_error(
            "ConnectionError: Service unavailable\n"
            "[123] Failed to execute script 'cyberghostvpn' due to unhandled exception!"
        )
        == "ConnectionError: Service unavailable"
    )
    assert (
        runner.clean_command_error(
            "[123] Failed to execute script 'cyberghostvpn' due to unhandled exception!", "Unavailable"
        )
        == "Unavailable"
    )


def test_server_inventory_filters_duplicates_and_invalid_loads():
    table = (
        "| 1 | Lisbon | lisbon-s405-i19 | 18% |\n"
        "| 2 | Lisbon | lisbon-s405-i19 | 18% |\n"
        "| 3 | Lisbon | lisbon-s405-i20 | 101% |\n"
    )
    completed = runner.subprocess.CompletedProcess([], 0, table, "")
    with mock.patch.object(runner, "system_binary", return_value="/usr/bin/cyberghostvpn"):
        with mock.patch.object(runner, "run_bounded", return_value=completed):
            servers = runner.get_servers_for_country("PT")
    assert len(servers) == 1
    assert servers[0]["server"] == "lisbon-s405-i19"


def test_server_inventory_reports_unparseable_success(capsys):
    completed = runner.subprocess.CompletedProcess([], 0, "Unexpected vendor response", "")
    with mock.patch.object(runner, "system_binary", return_value="/usr/bin/cyberghostvpn"):
        with mock.patch.object(runner, "run_bounded", return_value=completed):
            assert runner.get_servers_for_country("PT") == []
    assert "No selectable servers" in capsys.readouterr().err


def test_server_inventory_reports_expected_failures_to_stderr():
    import io
    from contextlib import redirect_stderr

    error = io.StringIO()
    with mock.patch.object(runner, "system_binary", side_effect=RuntimeError("CLI unavailable")):
        with redirect_stderr(error):
            assert runner.get_servers_for_country("PT") == []
    assert "Server inventory unavailable for PT" in error.getvalue()
    assert "CLI unavailable" in error.getvalue()


def test_streaming_service_discovery():
    table = (
        "+-----+-----------------------+--------------+\n"
        "| No. |        Service        | Country Code |\n"
        "+-----+-----------------------+--------------+\n"
        "|  1  |       Netflix US      |      US      |\n"
        "|  2  |       Netflix DE      |      DE      |\n"
    )
    completed = runner.subprocess.CompletedProcess(["cyberghostvpn"], 0, table, "")
    with mock.patch.object(runner, "system_binary", return_value="/usr/bin/cyberghostvpn"):
        with mock.patch.object(runner, "run_bounded", return_value=completed):
            services = runner.get_streaming_services("US")
            assert services == [{"value": "Netflix US", "label": "Netflix US"}]


def test_clean_command_error_drops_partial_traceback():
    raw = 'Traceback (most recent call last):\n  File "cyberghost_runner.py", line 738\n    r = api_get(url)'
    assert runner.clean_command_error(raw, "Try again") == "Try again"


def test_a_large_country_is_not_discarded_and_is_reused_while_fresh():
    """Germany's real table is over 16 KB; it used to be dropped as oversized output."""
    import cyberghost.vendor as vendor

    rows = [f"| {n} | Berlin | berlin-s{401 + n // 60}-i{n % 60 + 1:02d} | {n % 100}% |" for n in range(900)]
    script = f"print({chr(10).join(rows)!r})"
    assert len(script) > 16 * 1024
    real_run = runner.run_bounded
    with (
        mock.patch.object(runner, "system_binary", return_value="/usr/bin/cyberghostvpn"),
        mock.patch.object(
            runner, "run_bounded", side_effect=lambda argv, **kw: real_run([sys.executable, "-c", script], **kw)
        ),
    ):
        servers = runner.get_servers_for_country("DE")
    assert len(servers) == 900
    assert vendor.recent_servers("DE") == servers
    assert vendor.recent_servers("DE", "streaming") is None
    later = time.monotonic() + runner.VENDOR_INVENTORY_TTL_SECONDS + 1
    with mock.patch.object(vendor.time, "monotonic", return_value=later):
        assert vendor.recent_servers("DE") is None


def test_a_failed_cli_is_not_asked_again_at_once():
    """CyberGhost answers a burst with empty bodies, which crash its CLI after most of a second."""
    crashed = runner.subprocess.CompletedProcess([], 1, "", "JSONDecodeError")
    with (
        mock.patch.object(runner, "system_binary", return_value="/usr/bin/cyberghostvpn"),
        mock.patch.object(runner, "run_bounded", return_value=crashed) as run,
        mock.patch.object(runner, "live_server_inventory", return_value=None),
        mock.patch.object(runner, "reachable_endpoints", side_effect=lambda hosts, **kwargs: hosts[:1]),
    ):
        for _ in range(3):
            assert len(runner.select_native_candidates("PT")[1]) == 1
    assert run.call_count == 1


def test_a_hurried_timeout_does_not_silence_the_next_full_lookup():
    import cyberghost.vendor as vendor

    row = runner.subprocess.CompletedProcess([], 0, "| 1 | Lisbon | lisbon-s405-i19 | 18% |\n", "")
    slow = runner.subprocess.TimeoutExpired("vendor", 1)
    with (
        mock.patch.object(runner, "system_binary", return_value="/usr/bin/cyberghostvpn"),
        mock.patch.object(runner, "run_bounded", side_effect=[slow, row, slow]),
    ):
        assert runner.get_servers_for_country("PT", timeout=1) == []
        assert vendor.recent_servers("PT") is None
        servers = runner.get_servers_for_country("PT")
        assert servers
        # A concurrent lookup that fails must not replace a fresh answer.
        assert runner.get_servers_for_country("PT") == []
        assert vendor.recent_servers("PT") == servers

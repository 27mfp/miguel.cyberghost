"""The register reply must carry exactly one ok: the account link side effect
must not be reported as a failure.

This module avoids runner_support.load_runner() on purpose: it reloads the
cyberghost package, and a daemon imported here afterwards would keep exception
classes from a different module generation than the ones later test modules
raise (the suite-wide reload dance in runner_support).
"""

import importlib
import io
import json
import pathlib
import sys
import threading

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _daemon_module():
    return importlib.import_module("cyberghost_daemon")


class _ImmediateThread:
    def __init__(self, target=None, daemon=False):
        self._target = target

    def start(self):
        self._target()


def _run_register(monkeypatch, *, register=None, thread_real=False):
    daemon_module = _daemon_module()
    if register is not None:
        monkeypatch.setattr(daemon_module, "register", register)

    if not thread_real:

        class FakeThreading:
            Lock = threading.Lock
            Event = threading.Event

            @staticmethod
            def Thread(target=None, daemon=False):
                return _ImmediateThread(target=target, daemon=daemon)

        monkeypatch.setattr(daemon_module, "threading", FakeThreading)

    out = io.StringIO()
    daemon = daemon_module.CyberGhostDaemon(
        stdin_stream=io.StringIO(""),
        stdout_stream=out,
        enable_gdbus=False,
    )
    daemon.handle_command(
        {
            "id": 1,
            "op": "register",
            "username": "user@example.com",
            "password": "secret",
        }
    )
    lines = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
    replies = [msg for msg in lines if msg.get("type") == "response" and msg.get("action") == "register"]
    assert replies, "no register reply was emitted"
    return replies[-1]


def test_register_reply_reports_success_once(monkeypatch):
    reply = _run_register(
        monkeypatch,
        register=lambda username=None, password=None: {"ok": True, "account": "user@example.com", "source": "native"},
    )
    assert reply["ok"] is True
    assert "error" not in reply
    assert reply["account"] == "user@example.com"


def test_register_reply_still_reports_failures(monkeypatch):
    def fail(username=None, password=None):
        raise RuntimeError("Authentication failed (HTTP 401). Check your CyberGhost account credentials.")

    reply = _run_register(monkeypatch, register=fail, thread_real=True)
    assert reply["ok"] is False
    assert "Authentication failed" in reply["error"]

#!/usr/bin/python3 -Es
"""Persistent 100% stdlib NDJSON daemon for CyberGhost VPN (Omarchy 4.5+).

Architecture:
- Zero external Python dependencies (100% stdlib).
- Zero polling spawns: listens to NetworkManager via a single read-only
  `gdbus monitor` subprocess and reads interface counters directly from sysfs.
- Adaptive sysfs telemetry: 1 Hz only when panelOpen && connected, 0.1 Hz when
  panel closed & connected, and 0 Hz when disconnected.
- Triple orphan protection (0 marketplace capabilities):
  1. Linux PR_SET_PDEATHSIG(SIGTERM) on daemon and child gdbus monitor.
  2. Blocking stdin EOF watcher exits cleanly in <1 ms if parent dies.
  3. Graceful {"op": "shutdown"} command and SIGTERM/SIGINT handlers.
"""

from __future__ import annotations

import configparser
import contextlib
import ctypes
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import CancelledError
from typing import Any

# Ensure repo-local `cyberghost` package resolves cleanly under `-I` / `-Es`.
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from cyberghost.constants import INTERFACE  # noqa: E402
from cyberghost.credentials import load_account  # noqa: E402
from cyberghost.http_pool import InterfaceBindError, default_pool  # noqa: E402
from cyberghost.networkmanager import (  # noqa: E402
    active_wifi_ssid,
    connect,
    disconnect,
    fetch_public_ip_info,
    format_bytes,
    interface_counters,
    interface_operstate,
    logout,
    nm_activation_path,
    run_integrity_audit,
    status_dict,
)
from cyberghost.onboarding import check_dict, register  # noqa: E402
from cyberghost.server_data import (  # noqa: E402
    clear_memory_caches,
    known_country_inventory,
    last_connection,
    live_server_inventory,
    session_revoked,
    session_usable,
)
from cyberghost.server_selection import EndpointUnavailable, KeyExchangeRejected, probe_favorite_countries  # noqa: E402
from cyberghost.system import clean_command_error, lifecycle_lock  # noqa: E402
from cyberghost.validation import validate_country_code  # noqa: E402
from cyberghost.vendor import get_servers_for_country, recent_servers  # noqa: E402

PR_SET_PDEATHSIG = 1


def _set_pdeathsig() -> None:
    """Ask the Linux kernel to send SIGTERM if our parent process exits."""
    if not sys.platform.startswith("linux"):
        return
    try:
        libc = ctypes.CDLL("libc.so.6", use_errno=True)
        libc.prctl(PR_SET_PDEATHSIG, signal.SIGTERM)
    except OSError:
        pass


def register_reply_fields(res):
    """Drop register()'s own "ok" key: _reply carries the flag itself.

    Passing the result through **res raised TypeError — `_reply() got multiple
    values for argument 'ok'` — *after* the account had already been linked, so
    the panel showed a failure for a link that had succeeded.
    """
    return {key: value for key, value in (res or {}).items() if key != "ok"}


class CyberGhostDaemon:
    """Line-delimited JSON daemon serving the Omarchy singleton Service.qml."""

    def __init__(self, stdin_stream=None, stdout_stream=None, enable_gdbus: bool = True) -> None:
        self._stdin = stdin_stream or sys.stdin
        self._stdout = stdout_stream or sys.stdout
        self._enable_gdbus = enable_gdbus
        self._write_lock = threading.Lock()
        self._state_lock = threading.Lock()
        # Snapshots are taken and published one at a time, so an older one never lands last.
        self._reconcile_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._telemetry_wake = threading.Event()
        self._nm_debounce_event = threading.Event()

        self._panel_open: bool = False
        self._connected: bool = False
        self._active_country: str = ""
        self._active_server: str = ""
        self._connected_at: float = 0.0
        self._expect_disconnect: bool = False
        self._session_gen: int = 0
        self._connect_request: Any = None
        self._cancel_requested = False
        self._committing = False
        self._switch_offer: tuple[dict[str, Any], str] | None = None
        self._owned_activation = ""
        self._cached_ip_info: dict[str, Any] | None = None
        self._last_audit: dict[str, Any] | None = None
        self._last_ssid: str = ""

        # Rate tracking for sysfs telemetry
        self._prev_rx: int = -1
        self._prev_tx: int = -1
        self._prev_sample_at: float = 0.0

        self._gdbus_proc: subprocess.Popen[str] | None = None
        self._threads: list[threading.Thread] = []
        self._queries: list[threading.Thread] = []

    def emit(self, payload: dict[str, Any]) -> None:
        """Write one compact NDJSON line atomically to stdout."""
        line = json.dumps(payload, separators=(",", ":")) + "\n"
        with self._write_lock:
            try:
                self._stdout.write(line)
                self._stdout.flush()
            except (BrokenPipeError, OSError, ValueError):
                self._stop_event.set()

    def _reply(self, req_id: Any, ok: bool, **fields: Any) -> None:
        msg: dict[str, Any] = {"type": "response", "id": req_id, "ok": ok}
        msg.update(fields)
        self.emit(msg)

    def _event(self, name: str, **fields: Any) -> None:
        msg: dict[str, Any] = {"type": "event", "event": name}
        msg.update(fields)
        self.emit(msg)

    def _start_gdbus_monitor(self) -> None:
        """Watch NetworkManager D-Bus signals read-only (0 polling spawns)."""
        if not self._enable_gdbus:
            return
        gdbus = shutil.which("gdbus")
        if not gdbus:
            return

        def monitor_loop() -> None:
            while not self._stop_event.is_set():
                try:
                    proc = subprocess.Popen(  # noqa: S603 - fixed read-only system binary
                        [
                            gdbus,
                            "monitor",
                            "--system",
                            "--dest",
                            "org.freedesktop.NetworkManager",
                            "--object-path",
                            "/org/freedesktop/NetworkManager",
                        ],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL,
                        text=True,
                        preexec_fn=_set_pdeathsig,
                    )
                    self._gdbus_proc = proc
                    if proc.stdout is None:
                        continue
                    for line in proc.stdout:
                        if self._stop_event.is_set():
                            break
                        if any(
                            token in line
                            for token in (
                                "ActiveConnections",
                                "StateChanged",
                                "PrimaryConnection",
                                "PropertiesChanged",
                                "DeviceAdded",
                                "DeviceRemoved",
                            )
                        ):
                            self._nm_debounce_event.set()
                    proc.wait(timeout=2)
                except (OSError, subprocess.SubprocessError):
                    if self._stop_event.is_set():
                        break
                    self._stop_event.wait(3.0)
                finally:
                    self._terminate_gdbus()

        def debounce_loop() -> None:
            while not self._stop_event.is_set():
                if not self._nm_debounce_event.wait(timeout=1.0):
                    continue
                # Coalesce bursts of NM signals over 180 ms before checking once.
                self._stop_event.wait(0.18)
                self._nm_debounce_event.clear()
                if self._stop_event.is_set():
                    break
                self._reconcile_status(trigger="dbus")

        for target, name in ((monitor_loop, "nm-gdbus"), (debounce_loop, "nm-debounce")):
            t = threading.Thread(target=target, name=name, daemon=True)
            t.start()
            self._threads.append(t)

    def _terminate_gdbus(self) -> None:
        proc = self._gdbus_proc
        self._gdbus_proc = None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=1.0)
        except OSError:
            pass

    def _start_telemetry_loop(self) -> None:
        """Adaptive sysfs counter reader: 1 Hz open+connected, 0.1 Hz closed+connected, 0 Hz disconnected."""

        def loop() -> None:
            while not self._stop_event.is_set():
                with self._state_lock:
                    connected = self._connected
                    panel_open = self._panel_open
                    connected_at = self._connected_at

                if not connected:
                    self._prev_rx = -1
                    self._prev_tx = -1
                    self._prev_sample_at = 0.0
                    self._telemetry_wake.wait(timeout=30.0)
                    self._telemetry_wake.clear()
                    continue

                now = time.monotonic()
                counters = interface_counters()
                operstate = interface_operstate()
                if not counters and not operstate:
                    # Interface vanished unexpectedly; trigger immediate NM reconciliation.
                    self._nm_debounce_event.set()
                    self._telemetry_wake.wait(timeout=0.5)
                    self._telemetry_wake.clear()
                    continue

                rx = counters.get("rx_bytes", -1)
                tx = counters.get("tx_bytes", -1)
                rx_rate = -1.0
                tx_rate = -1.0
                if rx >= 0 and tx >= 0:
                    if self._prev_sample_at > 0 and rx >= self._prev_rx and tx >= self._prev_tx:
                        dt = now - self._prev_sample_at
                        if dt >= 0.4:
                            rx_rate = (rx - self._prev_rx) / dt
                            tx_rate = (tx - self._prev_tx) / dt
                    self._prev_rx = rx
                    self._prev_tx = tx
                    self._prev_sample_at = now

                uptime_sec = int(max(0.0, now - connected_at)) if connected_at > 0 else 0
                transfer = f"{format_bytes(rx)} received, {format_bytes(tx)} sent" if rx >= 0 and tx >= 0 else ""
                self._event(
                    "telemetry",
                    rx_bytes=rx,
                    tx_bytes=tx,
                    rx_rate=round(rx_rate, 1) if rx_rate >= 0 else -1,
                    tx_rate=round(tx_rate, 1) if tx_rate >= 0 else -1,
                    operstate=operstate,
                    transfer=transfer,
                    uptime_sec=uptime_sec,
                )

                interval = 1.0 if panel_open else 10.0
                self._telemetry_wake.wait(timeout=interval)
                self._telemetry_wake.clear()

        t = threading.Thread(target=loop, name="sysfs-telemetry", daemon=True)
        t.start()
        self._threads.append(t)

    def _invalidate_session_locked(self) -> int:
        """Advance the session generation and clear cached IP/audit state (caller holds _state_lock)."""
        self._session_gen += 1
        self._switch_offer = None
        self._cached_ip_info = None
        self._last_audit = None
        return self._session_gen

    def _emit_ip_cleared(self, generation: int) -> None:
        self._event(
            "ip_info",
            ip="",
            city="",
            country="",
            org="",
            source="",
            cleared=True,
            generation=generation,
        )

    def _reconcile_status(self, trigger: str = "manual") -> dict[str, Any]:
        with self._reconcile_lock:
            return self._reconcile_status_locked(trigger)

    def _reconcile_status_locked(self, trigger: str) -> dict[str, Any]:
        found: list[str] = []
        ssid_thread = threading.Thread(target=lambda: found.append(active_wifi_ssid()), daemon=True)
        ssid_thread.start()
        st = status_dict()
        if ssid_thread.is_alive():
            ssid_thread.join()
        ssid = found[0] if found else ""
        now_connected = bool(st.get("connected"))
        unexpected_drop = False
        transitioned = False
        invalidated_gen: int | None = None

        with self._state_lock:
            was_connected = self._connected
            if was_connected and not now_connected:
                transitioned = True
                if not self._expect_disconnect:
                    unexpected_drop = True
                self._expect_disconnect = False
                self._connected_at = 0.0
                self._active_server = ""
                self._owned_activation = ""
                invalidated_gen = self._invalidate_session_locked()
            elif not was_connected and now_connected:
                transitioned = True
                # The daemon restarted, or NetworkManager started the profile by itself.
                known = self._active_server or self._connect_request is not None or st.get("backend") == "legacy"
                if not known:
                    self._active_country, self._active_server = last_connection()
                self._connected_at = time.monotonic()
                invalidated_gen = self._invalidate_session_locked()
            self._connected = now_connected
            self._last_ssid = ssid
            active_country = self._active_country if now_connected else ""
            active_server = self._active_server if now_connected else ""
            uptime_sec = (
                int(max(0.0, time.monotonic() - self._connected_at)) if (now_connected and self._connected_at) else 0
            )
            generation = self._session_gen

        self._telemetry_wake.set()
        payload = {
            **st,
            "ssid": ssid,
            "active_country": active_country,
            "active_server": active_server,
            "uptime_sec": uptime_sec,
            "unexpected_drop": unexpected_drop,
            "trigger": trigger,
            "generation": generation,
        }
        self._event("status", **payload)
        if invalidated_gen is not None:
            self._emit_ip_cleared(invalidated_gen)

        if transitioned and now_connected:
            threading.Thread(
                target=self._run_local_audit,
                args=(generation, active_country),
                daemon=True,
            ).start()
        return payload

    def _run_local_audit(self, generation: int, expected_country: str) -> None:
        with self._state_lock:
            if self._session_gen != generation or not self._connected:
                return
            cached_ip = self._cached_ip_info
        audit = run_integrity_audit(expected_country=expected_country, cached_ip_info=cached_ip, fetch_ip=False)
        with self._state_lock:
            if self._session_gen != generation or not self._connected:
                return
            self._last_audit = audit
        self._event("integrity_audit", **audit, generation=generation)

    def _answer_query(self, req_id: Any, read) -> None:
        """Reads that spawn nmcli run off the stdin loop, so a cancel or connect never waits behind them."""

        def run() -> None:
            try:
                self._reply(req_id, True, **read())
            except Exception as exc:
                self._reply(req_id, False, error=clean_command_error(exc))

        query = threading.Thread(target=run, daemon=True)
        self._queries = [item for item in self._queries if item.is_alive()] + [query]
        query.start()

    def handle_command(self, raw_cmd: dict[str, Any]) -> bool:
        """Process one NDJSON command. Returns False when shutdown is requested."""
        req_id = raw_cmd.get("id")
        op = str(raw_cmd.get("op") or "").strip().lower()

        if op == "shutdown":
            for query in self._queries:
                if query.is_alive():
                    query.join(timeout=1.0)
            self._reply(req_id, True, op="shutdown")
            self.shutdown()
            return False

        if op == "set_ui_state":
            panel_open = bool(raw_cmd.get("panelOpen", False))
            with self._state_lock:
                self._panel_open = panel_open
                if not panel_open:
                    self._switch_offer = None
            self._telemetry_wake.set()
            self._reply(req_id, True, panelOpen=panel_open)
            return True

        if op == "status":

            def read_status():
                st = self._reconcile_status(trigger="command")
                with self._state_lock:
                    return {"status": st, "ip_info": self._cached_ip_info, "audit": self._last_audit}

            self._answer_query(req_id, read_status)
            return True

        if op == "onboarding_check":
            self._answer_query(req_id, lambda: {"onboarding": check_dict()})
            return True

        if op == "ip_info":
            allow_off_tunnel = raw_cmd.get("allowOffTunnel") is True

            def run_ip():
                live_status = status_dict()
                live_connected = bool(live_status.get("connected"))
                with self._state_lock:
                    needs_reconcile = live_connected != self._connected
                if needs_reconcile:
                    self._reconcile_status(trigger="ip_info")

                with self._state_lock:
                    generation = self._session_gen
                    started_connected = self._connected
                    expected_country = self._active_country if started_connected else ""

                bind_interface: str | None = None
                if not allow_off_tunnel:
                    if not started_connected:
                        self._reply(
                            req_id,
                            False,
                            code="off_tunnel_consent_required",
                            error=(
                                "VPN is disconnected; explicit confirmation is required "
                                "for an off-tunnel public IP lookup."
                            ),
                        )
                        return

                    live_interface = str(live_status.get("interface") or "")
                    route_audit = run_integrity_audit(
                        expected_country=expected_country, cached_ip_info=None, fetch_ip=False
                    )
                    route_enforced = (
                        live_interface == INTERFACE
                        and bool(route_audit.get("route", {}).get("ok"))
                        and bool(route_audit.get("ipv6", {}).get("ok"))
                        and bool(route_audit.get("dns", {}).get("ok"))
                    )
                    if not route_enforced:
                        self._reply(
                            req_id,
                            False,
                            code="off_tunnel_consent_required",
                            error=(
                                "VPN route check is not passing; explicit confirmation is required "
                                "for an off-tunnel public IP lookup."
                            ),
                        )
                        return
                    bind_interface = INTERFACE

                try:
                    info = fetch_public_ip_info(timeout=5.0, bind_interface=bind_interface)
                except InterfaceBindError:
                    self._reply(
                        req_id,
                        False,
                        code="off_tunnel_consent_required",
                        error=(
                            "VPN interface binding could not be enforced; explicit confirmation is required "
                            "for a public IP lookup."
                        ),
                    )
                    return

                if info is None:
                    self._reply(req_id, False, error="Could not determine public IP")
                    return

                still_connected = bool(status_dict().get("connected")) if started_connected else False
                with self._state_lock:
                    if self._session_gen != generation or (
                        started_connected and (not self._connected or not still_connected)
                    ):
                        self._reply(
                            req_id,
                            False,
                            code="stale_session",
                            error="VPN state changed during public IP lookup; result discarded.",
                        )
                        return
                    self._cached_ip_info = info

                self._event("ip_info", **info, generation=generation)
                self._reply(req_id, True, ip_info=info, generation=generation)
                if started_connected:
                    self._run_local_audit(generation, expected_country)

            threading.Thread(target=run_ip, daemon=True).start()
            return True

        if op == "integrity_audit":

            def run_audit():
                try:
                    with self._state_lock:
                        generation = self._session_gen
                        exp = str(raw_cmd.get("expectedCountry") or self._active_country or "")
                        cached_ip = self._cached_ip_info
                    # Keep integrity_audit strictly local even when fetchIp=True is passed.
                    audit = run_integrity_audit(expected_country=exp, cached_ip_info=cached_ip, fetch_ip=False)
                    with self._state_lock:
                        if self._session_gen != generation:
                            self._reply(
                                req_id,
                                False,
                                code="stale_session",
                                error="VPN state changed during integrity audit; result discarded.",
                            )
                            return
                        self._last_audit = audit
                    self._event("integrity_audit", **audit, generation=generation)
                    self._reply(req_id, True, audit=audit, generation=generation)
                except Exception as exc:
                    self._reply(req_id, False, error=clean_command_error(exc))

            threading.Thread(target=run_audit, daemon=True).start()
            return True

        if op == "servers":

            def run_servers():
                try:
                    cc = validate_country_code(raw_cmd.get("country") or "PT")
                    refresh = bool(raw_cmd.get("refresh", False))
                    relink_required = False
                    session = None
                    try:
                        session = load_account(None)
                        relink_required = not session_usable(session.get("jwt", ""))
                    except (OSError, RuntimeError, configparser.Error):
                        pass
                    if refresh and session and not relink_required:
                        live_server_inventory(cc, session, detailed=True)
                    inv = known_country_inventory(cc) or {
                        "country": cc,
                        "updated": 0,
                        "servers": [],
                        "cities": [],
                        "nospy_count": 0,
                    }
                    jwt = (session or {}).get("jwt", "")
                    inv["session_revoked"] = session_revoked(jwt)
                    inv["relink_required"] = relink_required or inv["session_revoked"]
                    self._reply(req_id, True, inventory=inv)
                    # Have the slow vendor lookup ready before Connect; it stalls inside a tunnel.
                    with self._state_lock:
                        idle = self._panel_open and not self._connected and self._connect_request is None
                    if idle and inv["relink_required"] and recent_servers(cc) is None:
                        get_servers_for_country(cc)
                except Exception as exc:
                    self._reply(req_id, False, error=clean_command_error(exc))

            threading.Thread(target=run_servers, daemon=True).start()
            return True

        if op == "probe_favorites":

            def run_probe():
                try:
                    codes = raw_cmd.get("countries") or []
                    if not isinstance(codes, list):
                        codes = []
                    rtts = probe_favorite_countries(codes, budget=float(raw_cmd.get("budget", 2.2)))
                    self._event("rtt_update", rtts=rtts)
                    self._reply(req_id, True, rtts=rtts)
                except Exception as exc:
                    self._reply(req_id, False, error=clean_command_error(exc))

            threading.Thread(target=run_probe, daemon=True).start()
            return True

        if op == "cancel_connect":
            with self._state_lock:
                accepted = (
                    self._connect_request is not None
                    and raw_cmd.get("request") == self._connect_request
                    and not self._committing
                )
                if accepted:
                    self._cancel_requested = True
                elif self._switch_offer and self._switch_offer[0]["id"] == raw_cmd.get("request"):
                    self._switch_offer = None
                    accepted = True
            self._reply(req_id, accepted, action=op)
            return True

        if op in ("connect", "retry_switch"):
            if req_id is None:
                self._reply(req_id, False, error="A connection request ID is required.")
                return True
            interrupt = op == "retry_switch"
            with self._state_lock:
                offer = self._switch_offer
                if self._connect_request is not None:
                    self._reply(req_id, False, error="A connection is already in progress.")
                    return True
                retry_path = ""
                if interrupt:
                    if not offer or offer[0].get("id") != raw_cmd.get("request") or not self._connected:
                        self._reply(req_id, False, error="The VPN session changed. Try again.")
                        return True
                    raw_cmd, retry_path = offer
                self._switch_offer = None
                self._connect_request = req_id
                self._cancel_requested = False
                self._committing = False
                start_gen = self._session_gen

            def checkpoint(stage="preparing"):
                if stage == "removed":
                    self._reconcile_status(trigger="switch_interrupted")
                with self._state_lock:
                    if self._cancel_requested:
                        raise CancelledError("Connection cancelled.")
                    if stage == "removing" and self._session_gen != start_gen:
                        raise RuntimeError("The VPN session changed. Try again.")
                    if stage == "commit":
                        self._committing = True
                    if stage in ("removing", "commit"):
                        self._expect_disconnect = True
                if stage == "commit":
                    self._event("committing", request=req_id)

            def run_connect():
                nonlocal start_gen
                original_path = ""
                try:
                    country = str(raw_cmd.get("country") or "PT")
                    city = raw_cmd.get("city") or None
                    server = raw_cmd.get("server") or None
                    nospy = bool(raw_cmd.get("nospy", False))
                    rotate = bool(raw_cmd.get("rotate", False))
                    split_lan = bool(raw_cmd.get("splitLan", False))
                    split_tailscale = bool(raw_cmd.get("splitTailscale", False))
                    split_docker = bool(raw_cmd.get("splitDocker", False))
                    custom_cidrs = raw_cmd.get("customCidrs") or None
                    dns_preset = str(raw_cmd.get("dnsPreset") or "cyberghost")
                    custom_dns = raw_cmd.get("customDns") or None
                    persist = bool(raw_cmd.get("persist", False))

                    with self._state_lock:
                        if interrupt and start_gen != self._session_gen:
                            raise RuntimeError("The VPN session changed. Try again.")
                        was_connected = self._connected
                        exclude = [self._active_server] if (rotate and self._active_server) else None
                        start_gen = self._invalidate_session_locked()
                    self._emit_ip_cleared(start_gen)

                    with lifecycle_lock():
                        if was_connected and not interrupt:
                            original_path = nm_activation_path()
                        with contextlib.redirect_stdout(io.StringIO()):
                            checkpoint()
                            res = connect(
                                country_code=country,
                                _retry_activation=retry_path,
                                _checkpoint=checkpoint,
                                server_type="traffic",
                                city=city,
                                server=None if rotate else server,
                                nospy_only=nospy,
                                exclude_servers=exclude,
                                split_lan=split_lan,
                                split_tailscale=split_tailscale,
                                split_docker=split_docker,
                                custom_cidrs=custom_cidrs,
                                dns_preset=dns_preset,
                                custom_dns=custom_dns,
                                persist=persist,
                            )

                        activated_path = nm_activation_path()
                    with self._state_lock:
                        self._connect_request = None
                        self._owned_activation = activated_path
                        self._connected = True
                        self._expect_disconnect = False
                        self._active_country = res.get("country", country)
                        self._active_server = str(res.get("server", "")).removesuffix(".cg-dialup.net")
                        self._connected_at = time.monotonic()
                        gen = self._invalidate_session_locked()
                        active_country = self._active_country

                    self._telemetry_wake.set()
                    self._emit_ip_cleared(gen)
                    self._reply(req_id, True, action="connect", **res)
                except Exception as exc:
                    try:
                        status = self._reconcile_status(trigger="connect_failed")
                        same_activation = bool(original_path and nm_activation_path() == original_path)
                    except (OSError, RuntimeError, subprocess.TimeoutExpired):
                        status = {}
                        same_activation = False
                    with self._state_lock:
                        self._connect_request = None
                        self._expect_disconnect = False
                        code = getattr(exc, "code", "")
                        rejected = isinstance(exc, KeyExchangeRejected) and self._owned_activation == original_path
                        if self._cancel_requested:
                            code = "cancelled"
                        elif (
                            (isinstance(exc, EndpointUnavailable) or rejected)
                            and same_activation
                            and not interrupt
                            and status.get("state") == "activated"
                            and self._session_gen == start_gen
                        ):
                            self._switch_offer = (raw_cmd.copy(), original_path)
                            code = "switch_rejected" if rejected else "switch_confirmation"
                    self._reply(
                        req_id,
                        False,
                        action="connect",
                        error=clean_command_error(exc),
                        endpoint_unavailable=isinstance(exc, EndpointUnavailable),
                        code=code,
                        statusUnknown=not status,
                    )
                    return
                self._reconcile_status(trigger="connect")
                self._run_local_audit(gen, active_country)

            threading.Thread(target=run_connect, daemon=True).start()
            return True

        if op == "disconnect":

            def run_disconnect():
                try:
                    with self._state_lock:
                        self._expect_disconnect = True
                    with lifecycle_lock():
                        with contextlib.redirect_stdout(io.StringIO()):
                            res = disconnect()
                    with self._state_lock:
                        self._connected = False
                        self._active_server = ""
                        self._connected_at = 0.0
                        gen = self._invalidate_session_locked()
                    self._telemetry_wake.set()
                    self._emit_ip_cleared(gen)
                    self._reply(req_id, True, action="disconnect", **res)
                    self._reconcile_status(trigger="disconnect")
                except Exception as exc:
                    with self._state_lock:
                        self._expect_disconnect = False
                    self._reply(
                        req_id,
                        False,
                        action="disconnect",
                        error=clean_command_error(exc),
                        code=getattr(exc, "code", ""),
                    )

            threading.Thread(target=run_disconnect, daemon=True).start()
            return True

        if op == "register":
            username = str(raw_cmd.get("username") or "")
            password = str(raw_cmd.get("password") or "")
            raw_cmd["password"] = ""

            def run_register():
                nonlocal username, password
                try:
                    with contextlib.redirect_stdout(io.StringIO()):
                        res = register(username=username, password=password)
                    clear_memory_caches()
                    self._reply(req_id, True, action="register", **register_reply_fields(res), onboarding=check_dict())
                except Exception as exc:
                    self._reply(req_id, False, action="register", error=clean_command_error(exc))
                finally:
                    username = ""
                    password = ""

            threading.Thread(target=run_register, daemon=True).start()
            return True

        if op == "logout":

            def run_logout():
                try:
                    with self._state_lock:
                        self._expect_disconnect = True
                    with lifecycle_lock():
                        with contextlib.redirect_stdout(io.StringIO()):
                            res = logout()
                    clear_memory_caches()
                    with self._state_lock:
                        self._connected = False
                        self._active_server = ""
                        self._connected_at = 0.0
                        gen = self._invalidate_session_locked()
                    self._telemetry_wake.set()
                    self._emit_ip_cleared(gen)
                    self._reply(req_id, True, action="logout", **res, onboarding=check_dict())
                    self._reconcile_status(trigger="logout")
                except Exception as exc:
                    with self._state_lock:
                        self._expect_disconnect = False
                    self._reply(req_id, False, action="logout", error=clean_command_error(exc))

            threading.Thread(target=run_logout, daemon=True).start()
            return True

        self._reply(req_id, False, error=f"Unknown daemon operation: {op}")
        return True

    def shutdown(self) -> None:
        self._stop_event.set()
        self._telemetry_wake.set()
        self._nm_debounce_event.set()
        self._terminate_gdbus()
        default_pool().close_all()

    def run(self) -> int:
        _set_pdeathsig()

        def handle_signal(signum, frame):
            self.shutdown()

        if threading.current_thread() is threading.main_thread():
            signal.signal(signal.SIGTERM, handle_signal)
            signal.signal(signal.SIGINT, handle_signal)

        self._start_gdbus_monitor()
        self._start_telemetry_loop()

        # Emit initial ready + onboarding + status snapshot asynchronously
        self._event("ready", pid=os.getpid())
        threading.Thread(target=self._initial_sync, daemon=True).start()

        try:
            for line in self._stdin:
                if self._stop_event.is_set():
                    break
                text = line.strip()
                if not text:
                    continue
                try:
                    cmd = json.loads(text)
                except ValueError:
                    self._reply(None, False, error="Invalid JSON request")
                    continue
                if not isinstance(cmd, dict):
                    self._reply(None, False, error="Request must be a JSON object")
                    continue
                if not self.handle_command(cmd):
                    break
        finally:
            self.shutdown()
        return 0

    def _initial_sync(self) -> None:
        def guarded(sync) -> None:
            try:
                sync()
            except Exception as exc:
                self._event("error", error=clean_command_error(exc))

        threading.Thread(target=guarded, args=(lambda: self._reconcile_status(trigger="startup"),), daemon=True).start()
        guarded(lambda: self._event("onboarding", onboarding=check_dict()))


def main() -> int:
    daemon = CyberGhostDaemon()
    # Forked probe workers close sys.stdin first, and would wait forever for the lock run() holds while reading it.
    sys.stdin = None
    return daemon.run()


if __name__ == "__main__":
    raise SystemExit(main())

"""100% stdlib thread-safe keep-alive HTTPS pool with pinned-IP SNI support.

Zero third-party dependencies (no requests, no urllib3). Credential-bearing
requests fail closed:
- TLS verification uses the system CA store with strict hostname checking.
- PinnedHTTPSConnection opens the TCP socket directly to a resolved IP while
  performing TLS/SNI and certificate verification strictly against the
  canonical hostname (e.g. ``*-rackNNN.nodes.gen4.ninja``).
- Environment proxies are never consulted (direct sockets only).
- HTTP redirects are never followed.
- Bodies are streamed with hard byte ceilings and monotonic deadlines.
"""

from __future__ import annotations

import base64
import http.client
import json
import socket
import ssl
import threading
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode, urlsplit

from .constants import INTERFACE, MAX_HTTP_RESPONSE_BYTES


class HttpError(OSError):
    """Base network error for stdlib HTTP requests."""


class HttpSSLError(HttpError):
    """TLS verification or handshake failure."""


class HttpTimeoutError(HttpError, TimeoutError):
    """Socket or wall-clock deadline timeout."""


class InterfaceBindError(HttpError):
    """Socket could not be bound to the requested network interface."""


def probe_interface_bind(interface: str) -> None:
    """Verify ``SO_BINDTODEVICE`` works for ``interface`` before any DNS or socket dial."""
    if not isinstance(interface, str) or not interface.strip() or "\x00" in interface:
        raise InterfaceBindError("Valid network interface name is required")
    so_bindtodevice = getattr(socket, "SO_BINDTODEVICE", None)
    if so_bindtodevice is None:
        raise InterfaceBindError("SO_BINDTODEVICE is unavailable on this platform")
    try:
        ifname = interface.encode("ascii") + b"\0"
    except UnicodeEncodeError as exc:
        raise InterfaceBindError(f"Invalid interface name {interface!r}") from exc
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, so_bindtodevice, ifname)
    except OSError as exc:
        raise InterfaceBindError(f"Could not bind socket to interface {interface}: {exc}") from exc
    finally:
        sock.close()


@dataclass
class HttpResponse:
    """Minimal response object compatible with existing callers and tests."""

    status_code: int
    headers: dict[str, str]
    _cyberghost_body: bytes
    reason: str = ""

    @property
    def content(self) -> bytes:
        return self._cyberghost_body

    @property
    def text(self) -> str:
        return self._cyberghost_body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self._cyberghost_body.decode("utf-8"))

    def iter_content(self, chunk_size: int = 8192):
        body = self._cyberghost_body
        for offset in range(0, len(body), max(1, chunk_size)):
            yield body[offset : offset + max(1, chunk_size)]

    def close(self) -> None:
        return None


class PinnedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPSConnection that dials ``connect_host`` (IP) while verifying TLS/SNI against ``host``."""

    def __init__(
        self,
        host: str,
        port: int | None = None,
        *,
        connect_host: str | None = None,
        bind_interface: str | None = None,
        ipv4_only: bool = False,
        timeout: float = 5.0,
        context: ssl.SSLContext | None = None,
    ) -> None:
        self._connect_host = connect_host
        self._bind_interface = bind_interface
        self._ipv4_only = ipv4_only
        if context is None:
            context = ssl.create_default_context()
            context.check_hostname = True
            context.verify_mode = ssl.CERT_REQUIRED
        self._tls_context = context
        super().__init__(host, port=port, timeout=timeout, context=context)

    def _create_socket(self, target: str) -> socket.socket:
        source_addr = getattr(self, "source_address", None)
        so_bindtodevice: int | None = None
        ifname = b""
        if self._bind_interface is not None:
            probe_interface_bind(self._bind_interface)
            so_bindtodevice = getattr(socket, "SO_BINDTODEVICE", None)
            if so_bindtodevice is None:
                raise InterfaceBindError("SO_BINDTODEVICE is unavailable on this platform")
            ifname = self._bind_interface.encode("ascii") + b"\0"

        family = socket.AF_INET if self._ipv4_only else socket.AF_UNSPEC
        infos = socket.getaddrinfo(target, self.port, family, socket.SOCK_STREAM)
        if not infos:
            raise OSError(f"No address records for {target}")

        # The tunnel traps IPv6, where each address would burn a full connect timeout first.
        infos.sort(key=lambda info: info[0] != socket.AF_INET)

        last_exc: OSError | None = None
        for af, socktype, proto, _canonname, sa in infos:
            sock: socket.socket | None = None
            try:
                sock = socket.socket(af, socktype, proto)
                sock.settimeout(self.timeout)
                if so_bindtodevice is not None:
                    try:
                        sock.setsockopt(socket.SOL_SOCKET, so_bindtodevice, ifname)
                    except OSError as exc:
                        raise InterfaceBindError(
                            f"Could not bind socket to interface {self._bind_interface}: {exc}"
                        ) from exc
                if source_addr:
                    sock.bind(source_addr)
                sock.connect(sa)
                return sock
            except InterfaceBindError:
                if sock is not None:
                    sock.close()
                raise
            except OSError as exc:
                last_exc = exc
                if sock is not None:
                    sock.close()

        if last_exc is not None:
            raise last_exc
        raise OSError(f"Could not connect to {target}:{self.port}")

    def connect(self) -> None:
        target = self._connect_host or self.host
        raw_sock = self._create_socket(target)
        try:
            self.sock = self._tls_context.wrap_socket(raw_sock, server_hostname=self.host)
        except BaseException:
            raw_sock.close()
            raise


def _default_ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    return ctx


def _read_http_response_bounded(
    resp: http.client.HTTPResponse,
    *,
    max_bytes: int = MAX_HTTP_RESPONSE_BYTES,
    deadline: float | None = None,
) -> bytes:
    """Read an ``http.client.HTTPResponse`` body with hard byte and deadline caps."""
    content_length = resp.getheader("Content-Length")
    if content_length and content_length.strip().isdigit() and int(content_length.strip()) > max_bytes:
        raise RuntimeError(f"HTTP response exceeds {max_bytes} bytes")

    chunks: list[bytes] = []
    total = 0
    while True:
        if deadline is not None and time.monotonic() >= deadline:
            raise RuntimeError("HTTP response timed out")
        chunk = resp.read(8192)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise RuntimeError(f"HTTP response exceeds {max_bytes} bytes")
        chunks.append(chunk)
    return b"".join(chunks)


def _tunnel_index() -> str:
    """Kernel index of the VPN interface; NetworkManager creates a new one for every connection."""
    try:
        with open(f"/sys/class/net/{INTERFACE}/ifindex", encoding="ascii") as stream:
            return stream.read().strip()
    except OSError:
        return ""


class KeepAliveHTTPSPool:
    """Small thread-safe keep-alive pool keyed by (canonical_host, port, connect_host)."""

    def __init__(self, max_per_host: int = 4, idle_ttl: float = 45.0) -> None:
        self._max_per_host = max_per_host
        self._idle_ttl = idle_ttl
        self._lock = threading.Lock()
        self._pool: dict[tuple[str, int, str | None], list[tuple[PinnedHTTPSConnection, float]]] = {}
        self._ssl_ctx: ssl.SSLContext | None = None
        self._tunnel = _tunnel_index()

    def _drop_stale_connections(self) -> str:
        """Connections opened before the tunnel came, went or was replaced only time out."""
        tunnel = _tunnel_index()
        if tunnel != self._tunnel:
            self._tunnel = tunnel
            self.close_all()
        return tunnel

    def _context(self) -> ssl.SSLContext:
        with self._lock:
            if self._ssl_ctx is None:
                self._ssl_ctx = _default_ssl_context()
            return self._ssl_ctx

    def _checkout(self, key: tuple[str, int, str | None], timeout: float) -> PinnedHTTPSConnection | None:
        now = time.monotonic()
        with self._lock:
            bucket = self._pool.get(key)
            while bucket:
                conn, stored_at = bucket.pop()
                if now - stored_at <= self._idle_ttl and conn.sock is not None:
                    try:
                        conn.sock.settimeout(timeout)
                        return conn
                    except OSError:
                        conn.close()
                else:
                    conn.close()
        return None

    def _checkin(self, key: tuple[str, int, str | None], conn: PinnedHTTPSConnection) -> None:
        if conn.sock is None:
            conn.close()
            return
        with self._lock:
            bucket = self._pool.setdefault(key, [])
            if len(bucket) < self._max_per_host:
                bucket.append((conn, time.monotonic()))
                return
        conn.close()

    def close_all(self) -> None:
        with self._lock:
            buckets = list(self._pool.values())
            self._pool.clear()
        for bucket in buckets:
            for conn, _ in bucket:
                try:
                    conn.close()
                except OSError:
                    pass

    def request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        json_payload: Any = None,
        body: bytes | None = None,
        auth: tuple[str, str] | None = None,
        connect_host: str | None = None,
        bind_interface: str | None = None,
        ipv4_only: bool = False,
        timeout: float | tuple[float, float] = (5.0, 12.0),
        deadline: float | None = None,
        max_bytes: int = MAX_HTTP_RESPONSE_BYTES,
        reuse: bool = True,
    ) -> HttpResponse:
        """Execute a direct, verified HTTPS request with no redirect following."""
        if bind_interface is not None:
            probe_interface_bind(bind_interface)

        parsed = urlsplit(url)
        if parsed.scheme.lower() != "https":
            raise RuntimeError("CyberGhost endpoint must use HTTPS")
        host = parsed.hostname
        if not host:
            raise RuntimeError("HTTPS URL missing hostname")
        port = parsed.port or 443

        path = parsed.path or "/"
        query_parts = []
        if parsed.query:
            query_parts.append(parsed.query)
        if params:
            query_parts.append(urlencode(params, doseq=True))
        if query_parts:
            path = f"{path}?{'&'.join(query_parts)}"

        # Never share or reuse pooled sockets when binding to a specific interface or IPv4-only.
        effective_reuse = reuse and bind_interface is None and not ipv4_only
        req_headers: dict[str, str] = {"Connection": "keep-alive" if effective_reuse else "close"}
        if headers:
            req_headers.update(headers)
        if auth is not None:
            raw_auth = f"{auth[0]}:{auth[1]}".encode()
            req_headers["Authorization"] = "Basic " + base64.b64encode(raw_auth).decode("ascii")

        payload_bytes: bytes | None = body
        if json_payload is not None:
            payload_bytes = json.dumps(json_payload, separators=(",", ":")).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json")
        if payload_bytes is not None:
            req_headers["Content-Length"] = str(len(payload_bytes))

        if isinstance(timeout, tuple):
            connect_timeout, read_timeout = float(timeout[0]), float(timeout[1])
        else:
            connect_timeout = read_timeout = float(timeout)

        key = (host.lower(), port, connect_host)
        tunnel = self._drop_stale_connections()
        ssl_ctx = self._context()

        # Try a pooled connection once; if the server closed an idle socket, retry cleanly on a fresh one.
        attempts = 2 if effective_reuse else 1
        for attempt in range(attempts):
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise HttpTimeoutError("HTTP request timed out")
                eff_connect = max(0.05, min(connect_timeout, remaining))
                eff_read = max(0.05, min(read_timeout, remaining))
            else:
                eff_connect = max(0.05, connect_timeout)
                eff_read = max(0.05, read_timeout)

            reused = False
            conn = self._checkout(key, eff_connect) if (effective_reuse and attempt == 0) else None
            if conn is not None:
                reused = True
            else:
                conn = PinnedHTTPSConnection(
                    host,
                    port=port,
                    connect_host=connect_host,
                    bind_interface=bind_interface,
                    ipv4_only=ipv4_only,
                    timeout=eff_connect,
                    context=ssl_ctx,
                )

            try:
                conn.request(method.upper(), path, body=payload_bytes, headers=req_headers)
                if conn.sock is not None:
                    conn.sock.settimeout(eff_read)
                raw_resp = conn.getresponse()
                resp_body = _read_http_response_bounded(raw_resp, max_bytes=max_bytes, deadline=deadline)
                resp_headers = {k: v for k, v in raw_resp.getheaders()}
                status_code = raw_resp.status
                reason = raw_resp.reason
                should_keep = (
                    effective_reuse
                    and not raw_resp.will_close
                    and resp_headers.get("Connection", "").lower() != "close"
                    and tunnel == _tunnel_index()  # it may have changed during this request
                )
                if should_keep:
                    self._checkin(key, conn)
                else:
                    conn.close()
                return HttpResponse(
                    status_code=status_code,
                    headers=resp_headers,
                    _cyberghost_body=resp_body,
                    reason=reason,
                )
            except InterfaceBindError:
                conn.close()
                raise
            except ssl.SSLError as exc:
                conn.close()
                raise HttpSSLError(str(exc)) from exc
            except TimeoutError as exc:
                conn.close()
                raise HttpTimeoutError(str(exc)) from exc
            except (
                http.client.RemoteDisconnected,
                http.client.CannotSendRequest,
                BrokenPipeError,
                ConnectionResetError,
            ) as exc:
                conn.close()
                if reused and attempt == 0:
                    continue
                raise HttpError(str(exc)) from exc
            except (http.client.HTTPException, OSError) as exc:
                conn.close()
                raise HttpError(str(exc)) from exc

        raise HttpError("HTTPS request failed")


_DEFAULT_POOL = KeepAliveHTTPSPool()


def default_pool() -> KeepAliveHTTPSPool:
    return _DEFAULT_POOL

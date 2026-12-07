"""HTTP transports: pinned endpoint TLS and the account JSON API (100% stdlib).

Credential-bearing requests fail closed: TLS verification stays on, proxies
cannot silently drop endpoint pinning, redirects are never followed, and bodies
are read with hard byte and monotonic deadline limits.
"""

import re
import signal
import socket
import threading
import time
from urllib.parse import urlsplit, urlunsplit

from .constants import ACCOUNT_API_BUDGET_SECONDS, API_BASE, MAX_HTTP_RESPONSE_BYTES, USER_AGENT
from .http_pool import HttpError, HttpResponse, HttpSSLError, HttpTimeoutError, PinnedHTTPSConnection, default_pool
from .validation import api_app_key, validate_api_credential

__all__ = [
    "HttpError",
    "HttpResponse",
    "HttpSSLError",
    "HttpTimeoutError",
    "PinnedHTTPSConnection",
    "api_get",
    "api_request",
    "build_device_payload",
    "build_login_payload",
    "dialup_tls_target",
    "mapped_https_get",
]


def _getaddrinfo_bounded(host, port, timeout):
    """Resolve one host without allowing libc DNS to defeat the connect budget."""
    if timeout is None or timeout <= 0:
        raise TimeoutError("DNS resolution timed out")
    if threading.current_thread() is not threading.main_thread():
        return socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)

    def on_alarm(signum, frame):
        raise TimeoutError("DNS resolution timed out")

    previous_handler = signal.getsignal(signal.SIGALRM)
    previous_timer = signal.setitimer(signal.ITIMER_REAL, 0)
    signal.signal(signal.SIGALRM, on_alarm)
    signal.setitimer(signal.ITIMER_REAL, timeout)
    try:
        return socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    finally:
        signal.setitimer(signal.ITIMER_REAL, *previous_timer)
        signal.signal(signal.SIGALRM, previous_handler)


def dialup_tls_target(url, timeout=3.5):
    """Return a canonical TLS URL and the IP behind a dialup endpoint.

    Current CyberGhost nodes resolve from ``*-sNNN-iNN.cg-dialup.net`` but
    present certificates for ``*-rackNNN.nodes.gen4.ninja``. Keep DNS pinning
    to the original dialup record while using the certificate's canonical
    hostname for SNI and hostname validation.
    """
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    match = re.fullmatch(r"([a-z0-9-]+)-s(\d+)-i\d+\.cg-dialup\.net", host, re.I)
    if not match:
        return url, None
    if parsed.scheme.lower() != "https":
        raise RuntimeError("CyberGhost endpoint must use HTTPS")

    try:
        addresses = _getaddrinfo_bounded(host, parsed.port or 443, timeout)
    except TimeoutError as exc:
        raise RuntimeError(f"Could not resolve CyberGhost endpoint {host}: DNS timed out") from exc
    except OSError as exc:
        raise RuntimeError(f"Could not resolve CyberGhost endpoint {host}") from exc
    if not addresses:
        raise RuntimeError(f"Could not resolve CyberGhost endpoint {host}")

    connect_host = addresses[0][4][0]
    canonical_host = f"{match.group(1).lower()}-rack{match.group(2)}.nodes.gen4.ninja"
    netloc = canonical_host
    if parsed.port:
        netloc += f":{parsed.port}"
    canonical_url = urlunsplit((parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment))
    return canonical_url, connect_host


def mapped_https_get(
    url,
    *,
    params=None,
    auth=None,
    headers=None,
    timeout=(3.5, 3.5),
    deadline=None,
    max_bytes=MAX_HTTP_RESPONSE_BYTES,
    resolve_timeout=3.5,
    pool=None,
):
    """GET a canonical CyberGhost node while connecting directly to its dialup IP."""
    if urlsplit(url).scheme.lower() != "https":
        raise RuntimeError("CyberGhost API endpoint must use HTTPS")
    canonical_url, connect_host = dialup_tls_target(url, timeout=resolve_timeout)
    http_pool = pool or default_pool()
    return http_pool.request(
        "GET",
        canonical_url,
        params=params,
        headers=headers,
        auth=auth,
        connect_host=connect_host,
        timeout=timeout,
        deadline=deadline,
        max_bytes=max_bytes,
        reuse=False,
    )


def api_get(url, params, token, secret, timeout=(3.5, 3.5), deadline=None):
    """Authenticated GET with strict TLS verification — fail closed."""
    try:
        resolve_timeout = min(3.5, deadline - time.monotonic()) if deadline is not None else 3.5
        return mapped_https_get(
            url,
            params=params,
            auth=(token, secret),
            timeout=timeout,
            deadline=deadline,
            resolve_timeout=resolve_timeout,
        )
    except HttpSSLError as ssl_err:
        # Never resend credentials over an unverified channel; a MITM here
        # would capture the account token/secret.
        host = url.split("/")[2] if "/" in url else url
        raise RuntimeError(
            f"TLS certificate verification failed for {host}. Refusing to send credentials "
            "over an unverified connection (check system CA certificates / proxy)."
        ) from ssl_err


def build_login_payload(username, password):
    return {"userName": username, "password": password}


def build_device_payload(machine_name):
    return {"data": {"linuxApp": True, "machineName": machine_name}}


def api_request(
    method, path, payload=None, jwt=None, budget=ACCOUNT_API_BUDGET_SECONDS, max_bytes=MAX_HTTP_RESPONSE_BYTES
):
    """Authenticated JSON request against the CyberGhost account API over pooled keep-alive HTTPS."""
    deadline = time.monotonic() + budget
    headers = {
        "Content-Type": "application/json",
        "x-app-key": api_app_key(),
        "User-Agent": USER_AGENT,
    }
    if jwt:
        headers["Authorization"] = f"Bearer {validate_api_credential(jwt, 'session token')}"
    try:
        return default_pool().request(
            method,
            API_BASE + path,
            json_payload=payload,
            headers=headers,
            timeout=(min(5.0, float(budget)), min(12.0, float(budget))),
            deadline=deadline,
            max_bytes=max_bytes,
            reuse=True,
        )
    except HttpSSLError as ssl_err:
        raise RuntimeError(
            "TLS certificate verification failed for CyberGhost API. Refusing to send credentials "
            "over an unverified connection (check system CA certificates / proxy)."
        ) from ssl_err

"""Endpoint candidate selection, reachability/RTT probing and hedged key exchange."""

import concurrent.futures
import multiprocessing
import multiprocessing.connection
import re
import signal
import socket
import threading
import time
from typing import Any, cast

from .constants import (
    DIALUP_CITY_MAP,
    DIALUP_INSTANCES,
    DIALUP_RACKS,
    ENDPOINT_PROBE_BUDGET_SECONDS,
    ENDPOINT_PROBE_GRACE_SECONDS,
    ENDPOINT_PROBE_TIMEOUT_SECONDS,
    HEDGED_ADDKEY_STAGGER_SECONDS,
    MAX_NATIVE_CANDIDATES,
    PROBE_SAMPLE_ROUNDS,
)
from .http_pool import HttpError
from .server_data import (
    extract_city_slug,
    is_nospy,
    known_servers,
    last_good_server,
    live_server_inventory,
    probe_sample,
    session_revoked,
    session_usable,
)
from .system import clean_command_error, response_json
from .transport import api_get
from .validation import validate_country_code, validate_endpoint_host, validate_server_selector
from .vendor import get_servers_for_country, recent_servers


class KeyExchangeRejected(RuntimeError):
    """The provider returned 401/403 for addKey, not necessarily for account login."""


class EndpointUnavailable(RuntimeError):
    """No reachable endpoint during preparation, before profile replacement."""


def _slug(name):
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def select_native_candidates(
    country_code,
    server_type="traffic",
    city=None,
    server=None,
    session=None,
    nospy_only=False,
    exclude_servers=None,
    checkpoint=None,
    switching=False,
    deadline=None,
):
    """Select validated, bounded native WireGuard endpoint candidates.

    Supports city filtering, NoSpy preference/filter, and Quick-Hop IP rotation
    via ``exclude_servers`` (excluding the currently active host).
    """
    cc = validate_country_code(country_code)
    selected_server = validate_server_selector(server) if server else None
    excluded = {str(item).strip().lower().removesuffix(".cg-dialup.net") for item in (exclude_servers or ()) if item}
    probe_options = {"checkpoint": checkpoint} if checkpoint else {}

    def ask_cli():
        # The optional CLI often stalls inside a tunnel.
        budget = {"timeout": 1} if switching else {}
        return get_servers_for_country(cc, server_type, **budget, **probe_options)

    cli_servers = [] if city or selected_server or nospy_only else recent_servers(cc, server_type)
    live_servers = None
    # The account's list answers long before the CLI starts, but it does not know torrent or streaming servers.
    if cli_servers is None and server_type in ("torrent", "streaming"):
        cli_servers = ask_cli()
    if not (selected_server or cli_servers):
        live_servers = live_server_inventory(cc, session)
    if cli_servers is None and not live_servers:
        cli_servers = ask_cli()
    if checkpoint:
        checkpoint()

    if city:
        city_slug = _slug(city)
    elif cc in DIALUP_CITY_MAP:
        city_slug = DIALUP_CITY_MAP[cc]
    elif cli_servers:
        city_slug = _slug(cli_servers[0]["city"])
    else:
        raise RuntimeError(f"No known WireGuard city for country '{cc}'.")

    def _filter_list(items):
        filtered = list(items)
        if city:
            city_matches = [name for name in filtered if _slug(extract_city_slug(name)) == city_slug]
            if city_matches:
                filtered = city_matches
        if nospy_only:
            nospy_matches = [name for name in filtered if is_nospy(name)]
            if nospy_matches:
                filtered = nospy_matches
        if excluded:
            rotated = [name for name in filtered if name not in excluded]
            if rotated:
                filtered = rotated
        return filtered

    if selected_server:
        candidates = [selected_server]
    elif cli_servers:
        candidates = _filter_list([item["server"] for item in cli_servers])
    elif live_servers:
        candidates = _filter_list(live_servers)
    else:
        reachable = []
        tried: set[str] = set()

        def probe(names, limit=ENDPOINT_PROBE_BUDGET_SECONDS):
            tried.update(names)
            budget = min(limit, _probe_budget(deadline))
            if not names or budget <= 0:
                return []
            return reachable_endpoints([f"{name}.cg-dialup.net" for name in names], budget=budget, **probe_options)

        if checkpoint:
            checkpoint()
        known = known_servers(cc)
        if known == []:
            raise RuntimeError(f"CyberGhost lists no WireGuard servers for {cc}. Choose another country.")
        known_filtered = _filter_list(known or [])
        # Probed on its own: the sampler shuffles, so list order cannot put it first.
        last_good = last_good_server(cc)
        if (
            last_good
            and (not known or last_good in known_filtered)
            and last_good not in excluded
            and is_nospy(last_good) == bool(nospy_only)
            and (not city or _slug(extract_city_slug(last_good)) == city_slug)
        ):
            # One connection attempt is all a single server needs; leave the time for the samples.
            reachable = probe([last_good], limit=ENDPOINT_PROBE_TIMEOUT_SECONDS)
        # One sample can land entirely on names that no longer resolve.
        for _ in range(PROBE_SAMPLE_ROUNDS):
            untried = [name for name in known_filtered if name not in tried]
            if reachable or not untried:
                break
            reachable = probe(probe_sample(untried, nospy_only=nospy_only))
        if not reachable:
            prefixes = [f"nospy{city_slug}", city_slug] if nospy_only else [city_slug]
            for prefix in prefixes:
                names = [f"{prefix}-s{rack}-i{idx}" for rack in DIALUP_RACKS for idx in DIALUP_INSTANCES]
                pool = [name for name in names if name not in excluded and name not in tried]
                if pool:
                    reachable = probe(pool)
                    break
        if not reachable:
            if session_revoked((session or {}).get("jwt", "")):
                raise EndpointUnavailable(
                    f"No reachable CyberGhost servers found for {cc}: CyberGhost refused the stored session "
                    "(error 2101). Relink your account to restore the live server list."
                )
            raise EndpointUnavailable(f"No reachable CyberGhost servers found for {cc}. Try another country.")
        candidates = [host[: -len(".cg-dialup.net")] for host in reachable]

    unique: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        if candidate not in seen:
            seen.add(candidate)
            unique.append(candidate)
    candidates = unique
    return cc, [f"{candidate}.cg-dialup.net" for candidate in candidates[:MAX_NATIVE_CANDIDATES]]


def _probe_endpoint(host, port=1337, timeout=ENDPOINT_PROBE_TIMEOUT_SECONDS):
    """Return (host, seconds) when the WireGuard API port accepts TCP, else (host, None)."""
    started = time.monotonic()
    try:
        address = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)[0][4]
        with socket.create_connection((str(address[0]), int(address[1])), timeout=timeout):
            pass
    except OSError:
        return host, None
    return host, time.monotonic() - started


def _probe_worker(host, output):
    """Isolate blocking NSS resolution so the parent can enforce its deadline."""
    signal.signal(signal.SIGTERM, signal.SIG_DFL)
    try:
        output.send(_probe_endpoint(host))
    finally:
        output.close()


def _probe_budget(deadline):
    """Probe budget bounded by the connect deadline; 0 means do not start another probe."""
    if deadline is None:
        return ENDPOINT_PROBE_BUDGET_SECONDS
    remaining = deadline - time.monotonic()
    return min(ENDPOINT_PROBE_BUDGET_SECONDS, remaining - 0.25) if remaining > 0.5 else 0.0


def reachable_endpoints_with_rtt(
    hosts, budget=ENDPOINT_PROBE_BUDGET_SECONDS, grace=ENDPOINT_PROBE_GRACE_SECONDS, *, checkpoint=None
):
    """Probe DNS/TCP in killable workers within a total deadline. Returns [(host, rtt_ms), ...]."""
    if not hosts or budget <= 0:
        return []
    context = multiprocessing.get_context("fork")
    deadline = time.monotonic() + budget
    first_answer_at = None
    answered: list[tuple[str, float]] = []
    pending: dict[Any, Any] = {}
    workers: list[Any] = []
    remaining_hosts = iter(hosts)

    def start_worker(host):
        reader, writer = context.Pipe(duplex=False)
        process = context.Process(target=_probe_worker, args=(host, writer))
        try:
            process.start()
        except BaseException:
            reader.close()
            writer.close()
            raise
        writer.close()
        workers.append(process)
        pending[reader] = process

    try:
        for _ in range(min(16, len(hosts))):
            if time.monotonic() >= deadline:
                break
            start_worker(next(remaining_hosts))
        while pending and len(answered) < MAX_NATIVE_CANDIDATES:
            limit = deadline
            if first_answer_at is not None and grace is not None:
                limit = min(deadline, first_answer_at + grace)
            remaining = limit - time.monotonic()
            if remaining <= 0:
                break
            if checkpoint:
                checkpoint()
                remaining = min(remaining, 0.1)
            for waited in multiprocessing.connection.wait(pending, timeout=remaining):
                reader = cast("Any", waited)
                process = pending.pop(reader)
                try:
                    host, latency = reader.recv()
                except EOFError:
                    latency = None
                finally:
                    reader.close()
                process.join(timeout=0)
                if latency is not None:
                    answered.append((host, round(latency * 1000.0, 1)))
                    if first_answer_at is None:
                        first_answer_at = time.monotonic()
                if len(answered) >= MAX_NATIVE_CANDIDATES or time.monotonic() >= limit:
                    break
                next_host = next(remaining_hosts, None)
                if next_host is not None:
                    start_worker(next_host)
    finally:
        for process in workers:
            if process.is_alive():
                process.kill()
        for process in workers:
            process.join()
            process.close()
        for reader in pending:
            reader.close()
    return sorted(answered, key=lambda item: item[1])


def reachable_endpoints(
    hosts, budget=ENDPOINT_PROBE_BUDGET_SECONDS, grace=ENDPOINT_PROBE_GRACE_SECONDS, *, checkpoint=None
):
    """Probe DNS/TCP and return reachable hostnames fastest-first."""
    results = reachable_endpoints_with_rtt(hosts, budget=budget, grace=grace, checkpoint=checkpoint)
    return [host for host, _ in results]


def probe_favorite_countries(country_codes, budget=2.2):
    """Lazily measure TCP:1337 RTT (ms) for at most 6 favorite/active countries.

    Never sweeps the full 94-country list; probes 2-3 sample hosts per requested
    country in parallel using lightweight threads with tight socket timeouts.
    """
    unique_codes: list[str] = []
    for raw in country_codes:
        try:
            cc = validate_country_code(raw)
        except ValueError:
            continue
        if cc not in unique_codes:
            unique_codes.append(cc)
        if len(unique_codes) >= 7:
            break

    if not unique_codes:
        return {}

    host_to_cc: dict[str, str] = {}
    for cc in unique_codes:
        known = known_servers(cc)
        if known:
            sample = probe_sample(known, size=2)
            for name in sample:
                host_to_cc[f"{name}.cg-dialup.net"] = cc
        else:
            city = DIALUP_CITY_MAP.get(cc)
            if city:
                for rack in (401, 405, 408):
                    host_to_cc[f"{city}-s{rack}-i01.cg-dialup.net"] = cc

    if not host_to_cc:
        return {}

    results: dict[str, dict[str, Any]] = {}
    lock = threading.Lock()
    timeout = min(1.5, max(0.3, float(budget)))

    def check_one(host):
        h, seconds = _probe_endpoint(host, port=1337, timeout=timeout)
        if seconds is None:
            return
        rtt_ms = max(1, int(round(seconds * 1000.0)))
        cc = host_to_cc[h]
        with lock:
            prev = results.get(cc)
            if prev is None or rtt_ms < prev["rtt_ms"]:
                results[cc] = {"rtt_ms": rtt_ms, "host": h.removesuffix(".cg-dialup.net")}

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(12, len(host_to_cc))) as pool:
        futures = [pool.submit(check_one, h) for h in host_to_cc]
        concurrent.futures.wait(futures, timeout=budget)
    return results


def probe_servers(country_codes, session=None):
    """Reachability report per country, preserving RTT in ms."""
    report: dict[str, dict[str, Any]] = {}
    for code in country_codes:
        cc = validate_country_code(code)
        city = DIALUP_CITY_MAP.get(cc)
        if not city:
            report[cc] = {"city": None, "reachable": []}
            continue
        known = known_servers(cc)
        names = (
            probe_sample(known)
            if known
            else [f"{city}-s{rack}-i{idx}" for rack in DIALUP_RACKS for idx in DIALUP_INSTANCES]
        )
        found = reachable_endpoints([f"{name}.cg-dialup.net" for name in names], budget=8, grace=None)
        report[cc] = {"city": city, "known": len(known or []), "reachable": [host.split(".")[0] for host in found]}
        if known == []:
            report[cc]["no_wireguard"] = True
        if session_usable((session or {}).get("jwt", "")):
            report[cc]["live"] = live_server_inventory(cc, session) or []
    return report


def _try_addkey(host, pub_key, token, secret, deadline):
    """Attempt one /addKey exchange. Returns (data, safe_host, error_msg, fatal_auth)."""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return None, None, "WireGuard connection attempt timed out", False
    safe_host = validate_endpoint_host(host)
    url = f"https://{safe_host}:1337/addKey"
    try:
        response = api_get(
            url,
            {"pubkey": pub_key},
            token,
            secret,
            timeout=(min(3.5, remaining), min(3.5, remaining)),
            deadline=deadline,
        )
        if response.status_code == 200:
            data = response_json(response)
            if data.get("status") == "OK" and data.get("server_key"):
                return data, safe_host, None, False
            if "error" in data:
                return None, None, str(data.get("error"))[:256], False
            return None, None, "CyberGhost returned an incomplete key exchange response", False
        if response.status_code in (401, 403):
            return (
                None,
                None,
                "Authentication failed. Verify your CyberGhost subscription, then use Link account "
                "in the plugin to refresh your device credentials.",
                True,
            )
        return None, None, f"CyberGhost API returned HTTP {response.status_code}", False
    except (HttpError, OSError) as req_err:
        return None, None, clean_command_error(req_err, "Network request failed")[:256], False
    except RuntimeError as api_err:
        return None, None, clean_command_error(api_err, "CyberGhost API request failed")[:256], False


def exchange_wireguard_key(candidates, pub_key, token, secret, country_code, deadline, *, checkpoint=None):
    """Perform bounded hedged 2-way key exchange against the selected endpoint candidates.

    Candidate 0 starts immediately; if it has not answered within 250 ms and a
    second candidate exists, candidate 1 is hedged in parallel and the first
    valid 200 OK wins. Remaining candidates run sequentially if both fail.
    """
    addkey_data = None
    connected_host = None
    last_error_msg = None
    cand_list = list(candidates)

    # Hedged 2-way fast path for the first two candidates
    start_idx = 0
    if len(cand_list) >= 2 and (deadline - time.monotonic()) > 0.3:
        start_idx = 2
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f0 = pool.submit(_try_addkey, cand_list[0], pub_key, token, secret, deadline)
            done, _ = concurrent.futures.wait({f0}, timeout=HEDGED_ADDKEY_STAGGER_SECONDS)
            if done:
                data, host, err, fatal = f0.result()
                if fatal:
                    raise KeyExchangeRejected(err)
                if data is not None:
                    return data, host
                last_error_msg = err
                start_idx = 1  # f0 failed fast; try cand_list[1] next sequentially
            else:
                f1 = pool.submit(_try_addkey, cand_list[1], pub_key, token, secret, deadline)
                pending = {f0, f1}
                auth_error = None
                while pending:
                    rem = max(0.05, deadline - time.monotonic())
                    finished, pending = concurrent.futures.wait(
                        pending, timeout=rem, return_when=concurrent.futures.FIRST_COMPLETED
                    )
                    if not finished:
                        last_error_msg = "WireGuard connection attempt timed out"
                        break
                    for fut in finished:
                        data, host, err, fatal = fut.result()
                        if fatal:
                            # One endpoint can reject a key that its already-running peer accepts.
                            auth_error = err
                            continue
                        if data is not None:
                            return data, host
                        if err:
                            last_error_msg = err
                if auth_error:
                    raise KeyExchangeRejected(auth_error)

    for host in cand_list[start_idx:]:
        if checkpoint:
            checkpoint()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            last_error_msg = "WireGuard connection attempt timed out"
            break
        data, ok_host, err, fatal = _try_addkey(host, pub_key, token, secret, deadline)
        if fatal:
            raise KeyExchangeRejected(err)
        if data is not None:
            addkey_data = data
            connected_host = ok_host
            break
        if err:
            last_error_msg = err

    if not addkey_data:
        err = f"Could not establish WireGuard key exchange with CyberGhost servers in {country_code}."
        if last_error_msg:
            err += f" ({last_error_msg})"
        if last_error_msg and re.search(r"TLS|certificate|hostname|SSL", last_error_msg, re.I):
            err += " Check your system clock, CA certificates and network, then retry or refresh with Link account."
        # Only failed reachability probes establish endpoint unavailability.
        raise RuntimeError(err)
    return addkey_data, connected_host

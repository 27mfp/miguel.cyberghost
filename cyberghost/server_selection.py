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
)
from .http_pool import HttpError
from .server_data import (
    extract_city_slug,
    is_nospy,
    known_servers,
    last_good_server,
    live_server_inventory,
    probe_sample,
    session_rejected,
    session_usable,
)
from .system import clean_command_error, response_json
from .transport import api_get
from .validation import validate_country_code, validate_endpoint_host, validate_server_selector
from .vendor import get_servers_for_country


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
    cli_servers = []
    if not (city or selected_server or nospy_only):
        # The optional CLI often stalls inside a tunnel. Keep cold-start discovery unchanged.
        if switching:
            cli_servers = get_servers_for_country(cc, server_type, timeout=1, **probe_options)
        else:
            cli_servers = get_servers_for_country(cc, server_type, **probe_options)
        if checkpoint:
            checkpoint()
    live_servers = None if selected_server or cli_servers else live_server_inventory(cc, session)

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
        if checkpoint:
            checkpoint()
        known = known_servers(cc)
        if known == []:
            raise RuntimeError(f"CyberGhost lists no WireGuard servers for {cc}. Choose another country.")
        if known:
            known_filtered = _filter_list(known)
            if known_filtered:
                probe_budget = _probe_budget(deadline)
                budget_kwargs = {"budget": probe_budget} if probe_budget is not None else {}
                # The endpoint that last connected for this country is probed
                # explicitly first, outside the random sampler: the sampler
                # shuffles its queues, so list order would not guarantee it. It
                # must still be eligible after filters and exclusions, and a
                # failed probe is not retried.
                last_good = last_good_server(cc)
                if last_good in known_filtered:
                    tried.add(last_good)
                    reachable = reachable_endpoints([f"{last_good}.cg-dialup.net"], **budget_kwargs, **probe_options)
                else:
                    reachable = []
                # One random sample can land entirely on instance numbers whose
                # records no longer resolve, and the low numbers rot first.
                # Further fresh samples are taken from the untried names while
                # the connection deadline allows.
                for _ in range(3):
                    remaining_pool = [name for name in known_filtered if name not in tried]
                    if not remaining_pool or (probe_budget is not None and probe_budget <= 0):
                        break
                    pool = [name for name in probe_sample(remaining_pool, nospy_only=nospy_only) if name not in tried]
                    if not pool:
                        break
                    tried.update(pool)
                    probe_budget = _probe_budget(deadline)
                    budget_kwargs = {"budget": probe_budget} if probe_budget is not None else {}
                    reachable = reachable_endpoints(
                        [f"{name}.cg-dialup.net" for name in pool], **budget_kwargs, **probe_options
                    )
                    if reachable:
                        break
        if not reachable:
            prefix = f"nospy{city_slug}" if nospy_only else city_slug
            pool = [
                f"{prefix}-s{rack}-i{idx}.cg-dialup.net"
                for rack in DIALUP_RACKS
                for idx in DIALUP_INSTANCES
                if f"{prefix}-s{rack}-i{idx}" not in excluded and f"{prefix}-s{rack}-i{idx}" not in tried
            ]
            if not pool:
                pool = [
                    f"{city_slug}-s{rack}-i{idx}.cg-dialup.net"
                    for rack in DIALUP_RACKS
                    for idx in DIALUP_INSTANCES
                    if f"{city_slug}-s{rack}-i{idx}" not in tried
                ]
            rack_budget = _probe_budget(deadline)
            if rack_budget is not None and rack_budget <= 0:
                reachable = []
            else:
                rack_kwargs = {"budget": rack_budget} if rack_budget is not None else {}
                reachable = reachable_endpoints(pool, **rack_kwargs, **probe_options)
        if not reachable:
            jwt = (session or {}).get("jwt", "") if isinstance(session, dict) else ""
            if session_rejected(jwt):
                raise EndpointUnavailable(
                    f"No reachable CyberGhost servers found for {cc}: CyberGhost refused the stored session "
                    "(error 2101) — relink your account to restore the live server list."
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
    """Remaining probe budget bounded by the connect deadline; None keeps the default."""
    if deadline is None:
        return None
    remaining = deadline - time.monotonic()
    if remaining <= 0.5:
        return 0.0
    return min(ENDPOINT_PROBE_BUDGET_SECONDS, remaining - 0.25)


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

"""Server inventory, in-memory cache with batched flush, and session metadata."""

import base64
import binascii
import configparser
import fcntl
import hashlib
import json
import os
import random
import re
import stat
import sys
import tempfile
import threading
import time
from typing import Any

from .constants import (
    ACCOUNT_LOCATION_TTL_SECONDS,
    CITY_MAP,
    LIVE_INVENTORY_BUDGET_SECONDS,
    MAX_INVENTORY_RESPONSE_BYTES,
    MAX_SERVER_LIST_BYTES,
    PROBE_SAMPLE_SIZE,
    SERVER_CACHE_RELATIVE_PATH,
    SYNC_BACKOFF_SECONDS,
    SYNC_LOCK_RELATIVE_PATH,
    SYNC_PACE_SECONDS,
    SYNC_REFRESH_SECONDS,
    SYNC_STATE_RELATIVE_PATH,
)
from .credentials import load_account
from .system import clean_command_error, invoking_user, response_json, user_file_lock
from .transport import api_request
from .validation import validate_country_code, validate_server_selector

_CACHE_LOCK = threading.Lock()
# In-memory cache: (path, mtime_ns, size) -> parsed dict
_SERVER_CACHE_MEMORY: tuple[str, int, int, dict[str, Any]] | None = None
# In-memory /my/account location cache: (jwt_fp, monotonic_expiry, (uid, lat, lon))
_ACCOUNT_LOCATION_CACHE: tuple[str, float, tuple[str, float, float]] | None = None


def clear_memory_caches():
    """Reset in-memory caches (used on logout or in tests)."""
    global _SERVER_CACHE_MEMORY, _ACCOUNT_LOCATION_CACHE
    with _CACHE_LOCK:
        _SERVER_CACHE_MEMORY = None
        _ACCOUNT_LOCATION_CACHE = None


def group_server_names(names):
    """{"lisbon-s405": [1, 2, ...]}: the compact form used on disk."""
    grouped: dict[str, list[int]] = {}
    for name in names:
        prefix, _, instance = name.rpartition("-i")
        grouped.setdefault(prefix, []).append(int(instance))
    return {prefix: sorted(set(numbers)) for prefix, numbers in sorted(grouped.items())}


def expand_server_names(grouped, limit=20000):
    """Inverse of group_server_names; every name is strictly validated."""
    names: list[str] = []
    if not isinstance(grouped, dict):
        return names
    for prefix, numbers in grouped.items():
        if not isinstance(prefix, str) or not isinstance(numbers, list):
            continue
        for number in numbers:
            if isinstance(number, bool) or not isinstance(number, int) or not 0 <= number < 10000:
                continue
            try:
                names.append(validate_server_selector(f"{prefix}-i{number:02d}"))
            except ValueError:
                continue
            if len(names) >= limit:
                return names
    return names


def _read_server_list(path):
    global _SERVER_CACHE_MEMORY
    try:
        info = os.stat(path)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_SERVER_LIST_BYTES:
            return {}
        with _CACHE_LOCK:
            if (
                _SERVER_CACHE_MEMORY is not None
                and _SERVER_CACHE_MEMORY[0] == path
                and _SERVER_CACHE_MEMORY[1] == info.st_mtime_ns
                and _SERVER_CACHE_MEMORY[2] == info.st_size
            ):
                return _SERVER_CACHE_MEMORY[3]
        with open(path, encoding="utf-8") as stream:
            data = json.load(stream)
    except (OSError, UnicodeError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    with _CACHE_LOCK:
        try:
            st = os.stat(path)
            _SERVER_CACHE_MEMORY = (path, st.st_mtime_ns, st.st_size, data)
        except OSError:
            pass
    return data


def server_cache_path():
    return os.path.join(invoking_user().pw_dir, SERVER_CACHE_RELATIVE_PATH)


def extract_city_slug(server_name):
    """Extract city slug from a validated server selector like ``madrid-s402-i01``."""
    base = re.sub(r"-s\d+-i\d+$", "", str(server_name).lower())
    if base.startswith("nospy") and len(base) > 5:
        return base[5:]
    return base


def known_servers(country_code):
    """Real server names for a country from the user's cache.

    None means the country has not been fetched yet; an empty list means
    CyberGhost listed no WireGuard servers there.
    """
    cc = validate_country_code(country_code)
    countries = _read_server_list(server_cache_path()).get("countries")
    if not isinstance(countries, dict):
        return None
    cached = countries.get(cc)
    if not isinstance(cached, dict) or not isinstance(cached.get("servers"), dict):
        return None
    return expand_server_names(cached["servers"])


def known_country_inventory(country_code):
    """Rich country inventory from cache: cities, NoSpy flag, and last observed load %."""
    cc = validate_country_code(country_code)
    countries = _read_server_list(server_cache_path()).get("countries")
    if not isinstance(countries, dict):
        return None
    cached = countries.get(cc)
    if not isinstance(cached, dict) or not isinstance(cached.get("servers"), dict):
        return None
    names = expand_server_names(cached["servers"])
    raw_meta = cached.get("meta")
    meta: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
    cities: dict[str, list[dict[str, Any]]] = {}
    items: list[dict[str, Any]] = []
    nospy_count = 0
    for name in names:
        raw_info = meta.get(name)
        info: dict[str, Any] = raw_info if isinstance(raw_info, dict) else {}
        city_slug = str(info.get("city") or extract_city_slug(name))
        load = info.get("load")
        nospy = bool(info.get("nospy", is_nospy(name)))
        full = bool(info.get("full", False))
        if nospy:
            nospy_count += 1
        entry = {
            "server": name,
            "city": city_slug,
            "load": round(float(load), 1) if isinstance(load, (int, float)) and not isinstance(load, bool) else None,
            "nospy": nospy,
            "full": full,
        }
        items.append(entry)
        cities.setdefault(city_slug, []).append(entry)
    return {
        "country": cc,
        "updated": cached.get("updated", 0),
        "servers": items,
        "cities": sorted(cities.keys()),
        "nospy_count": nospy_count,
    }


def _write_server_cache_atomic(path, countries):
    global _SERVER_CACHE_MEMORY
    temp_name = None
    directory = os.path.dirname(path)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    try:
        with tempfile.NamedTemporaryFile("w", dir=directory, delete=False, prefix=".servers_", encoding="utf-8") as tf:
            temp_name = tf.name
            payload = {"countries": countries}
            json.dump(payload, tf, separators=(",", ":"))
        os.replace(temp_name, path)
        temp_name = None
        try:
            st = os.stat(path)
            with _CACHE_LOCK:
                _SERVER_CACHE_MEMORY = (path, st.st_mtime_ns, st.st_size, payload)
        except OSError:
            pass
    finally:
        if temp_name:
            try:
                os.unlink(temp_name)
            except OSError:
                pass


def _build_country_cache_entry(names, detailed=None):
    entry: dict[str, Any] = {
        "updated": int(time.time()),
        "servers": group_server_names(names),
    }
    if detailed:
        # Keep compact metadata for top 64 lowest-load servers so servers.json stays tiny.
        meta: dict[str, dict[str, Any]] = {}
        for item in detailed[:64]:
            name = item.get("name") or item.get("server")
            if not name:
                continue
            meta[name] = {
                "city": item.get("city") or extract_city_slug(name),
                "load": round(float(item.get("load", 100.0)), 1),
                "nospy": bool(item.get("nospy", is_nospy(name))),
                "full": bool(item.get("full", False)),
            }
        if meta:
            entry["meta"] = meta
    return entry


def last_good_path():
    """Path of the per-country last-connected-server record, inside the cache dir."""
    return os.path.join(os.path.dirname(server_cache_path()), "lastgood.json")


def _read_last_good():
    """Validated last-good mapping; missing or invalid data is treated as a miss."""
    path = last_good_path()
    try:
        with open(path, encoding="utf-8") as stream:
            data = json.load(stream)
    except (OSError, UnicodeError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    clean: dict[str, str] = {}
    for country, server in data.items():
        try:
            clean[validate_country_code(country)] = validate_server_selector(server)
        except (AttributeError, TypeError, ValueError):
            continue
    return clean


def remember_last_good(country_code, server):
    """Remember the server that last connected for a country, for session-less fallback."""
    try:
        country = validate_country_code(country_code)
        name = validate_server_selector(str(server).removesuffix(".cg-dialup.net"))
        path = last_good_path()
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        with _CACHE_LOCK:
            state = _read_last_good()
            state.pop(country, None)
            state[country] = name  # last in the file: the most recent connection
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".lg_")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(state, fh)
                os.replace(tmp, path)
            except OSError:
                os.unlink(tmp)
                raise
    except (OSError, ValueError):
        # A cache failure must never turn a successful connection into a failure.
        pass


def last_good_server(country_code):
    """The server that last connected for this country, or None."""
    try:
        country = validate_country_code(country_code)
    except ValueError:
        return None
    with _CACHE_LOCK:
        state = _read_last_good()
    return state.get(country)


def last_connection():
    """(country, server) of the most recent connection, or empty strings."""
    with _CACHE_LOCK:
        state = _read_last_good()
    return next(reversed(state.items()), ("", ""))


def remember_servers(country_code, names, detailed=None):
    """Best-effort: keep the latest live list and metadata so later fallbacks stay current."""
    path = server_cache_path()
    try:
        directory = os.path.dirname(path)
        os.makedirs(directory, mode=0o700, exist_ok=True)
        with user_file_lock(path + ".lock"):
            data = _read_server_list(path)
            countries = dict(data.get("countries")) if isinstance(data.get("countries"), dict) else {}
            countries[validate_country_code(country_code)] = _build_country_cache_entry(names, detailed=detailed)
            _write_server_cache_atomic(path, countries)
    except (OSError, ValueError, RuntimeError):
        pass


def remember_servers_batch(updates):
    """Flush multiple country updates in a single atomic rewrite of servers.json."""
    if not updates:
        return
    path = server_cache_path()
    try:
        directory = os.path.dirname(path)
        os.makedirs(directory, mode=0o700, exist_ok=True)
        with user_file_lock(path + ".lock"):
            data = _read_server_list(path)
            countries = dict(data.get("countries")) if isinstance(data.get("countries"), dict) else {}
            for cc, (names, detailed) in updates.items():
                countries[validate_country_code(cc)] = _build_country_cache_entry(names, detailed=detailed)
            _write_server_cache_atomic(path, countries)
    except (OSError, ValueError, RuntimeError):
        pass


def is_nospy(name):
    # NoSpy servers are a separately sold add-on; use them only when explicitly requested or as last choice.
    return name.startswith("nospy")


def probe_sample(names, size=PROBE_SAMPLE_SIZE, nospy_only=False):
    """Spread a probe across cities and racks, randomly within each."""
    if nospy_only:
        filtered = [name for name in names if is_nospy(name)]
        names = filtered or names
    else:
        regular = [name for name in names if not is_nospy(name)]
        names = regular or names
    by_prefix: dict[str, list[str]] = {}
    for name in names:
        by_prefix.setdefault(name.rpartition("-i")[0], []).append(name)
    queues = list(by_prefix.values())
    for queue in queues:
        random.shuffle(queue)
    random.shuffle(queues)
    sample: list[str] = []
    while queues and len(sample) < size:
        for queue in list(queues):
            if queue:
                sample.append(queue.pop())
            if not queue:
                queues.remove(queue)
            if len(sample) >= size:
                break
    return sample


def jwt_expiry(jwt):
    """Return the token's `exp` (epoch seconds) without verifying it, or None."""
    try:
        payload = jwt.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        expiry = claims.get("exp") if isinstance(claims, dict) else None
        return int(expiry) if isinstance(expiry, (int, float)) and not isinstance(expiry, bool) else None
    except (IndexError, ValueError, TypeError, UnicodeError, binascii.Error):
        return None


def _session_fingerprint(jwt):
    return hashlib.sha256(jwt.encode("utf-8")).hexdigest()[:32]


def session_revoked(jwt):
    """Only an explicit provider code for this token warrants the recovery banner."""
    if not jwt:
        return False
    state = _read_server_list(_sync_state_path())
    return state.get("rejection_code") == 2101 and state.get("rejected_session") == _session_fingerprint(jwt)


def reject_session(jwt, response=None):
    """Remember that CyberGhost refused this token (401), even without an exp."""
    global _ACCOUNT_LOCATION_CACHE
    with _CACHE_LOCK:
        _ACCOUNT_LOCATION_CACHE = None
    path = _sync_state_path()
    try:
        state = _read_server_list(path)
        state = dict(state)
        state["rejected_session"] = _session_fingerprint(jwt)
        state.pop("rejection_code", None)
        try:
            if response_json(response).get("error_code") in (2101, "2101"):
                state["rejection_code"] = 2101
        except RuntimeError:
            pass  # A non-JSON 401 still invalidates the session.
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", dir=os.path.dirname(path), delete=False, prefix=".sync_", encoding="utf-8"
        ) as tf:
            json.dump(state, tf)
            temp_name = tf.name
        os.replace(temp_name, path)
    except OSError:
        pass


def session_usable(jwt, now=None):
    if not jwt:
        return False
    if _read_server_list(_sync_state_path()).get("rejected_session") == _session_fingerprint(jwt):
        return False
    expiry = jwt_expiry(jwt)
    return expiry is None or expiry > (now if now is not None else time.time()) + 60


def account_user_id(jwt):
    """Best-effort numeric account id, which CyberGhost's server filters accept."""
    try:
        res = api_request("GET", "/my/account?fields=(id)&language=en", jwt=jwt, budget=10)
        user_id = str(response_json(res).get("id", "")) if res.status_code == 200 else ""
    except (OSError, RuntimeError, ValueError):
        return ""
    return user_id if user_id.isdigit() else ""


def _number(value):
    """Accept JSON numbers or numeric strings; None for anything else."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str) and re.fullmatch(r"-?\d{1,9}(?:\.\d{1,20})?", value.strip()):
        return float(value)
    return None


def account_location(jwt, use_cache=True):
    """User id plus CyberGhost's IP-based location, cached for 15 minutes."""
    return account_location_status(jwt, use_cache=use_cache)[1]


def account_location_status(jwt, use_cache=False):
    """(HTTP status, location or None), with optional 15-minute in-memory TTL cache."""
    global _ACCOUNT_LOCATION_CACHE
    fp = f"{invoking_user().pw_dir}:{_session_fingerprint(jwt)}" if jwt else ""
    now = time.monotonic()
    if use_cache and fp:
        with _CACHE_LOCK:
            cached = _ACCOUNT_LOCATION_CACHE
            if cached is not None and cached[0] == fp and now < cached[1]:
                return 200, cached[2]

    res = api_request(
        "GET", "/my/account?fields=(id,location)&language=en", jwt=jwt, budget=LIVE_INVENTORY_BUDGET_SECONDS
    )
    if res.status_code == 401:
        reject_session(jwt, res)
    if res.status_code != 200:
        return res.status_code, None
    data = response_json(res)
    location = data.get("location") if isinstance(data.get("location"), dict) else {}
    latitude, longitude = _number(str(location.get("latitude", ""))), _number(str(location.get("longitude", "")))
    user_id = str(data.get("id", ""))
    if latitude is None or longitude is None or not user_id.isdigit():
        return res.status_code, None
    where = (user_id, latitude, longitude)
    if fp:
        with _CACHE_LOCK:
            _ACCOUNT_LOCATION_CACHE = (fp, now + ACCOUNT_LOCATION_TTL_SECONDS, where)
    return res.status_code, where


def parse_live_inventory_detailed(data, max_items=8192):
    """Collect validated server dicts with load %, full flag, NoSpy flag, and city."""
    found: dict[str, dict[str, Any]] = {}
    stack = [(data, 0, "")]
    visited = 0
    while stack and visited < 4 * max_items:
        node, depth, parent_city = stack.pop()
        visited += 1
        if depth > 6:
            continue
        if isinstance(node, list):
            stack.extend((item, depth + 1, parent_city) for item in node[:max_items])
        elif isinstance(node, dict):
            city_hint = parent_city
            raw_city = node.get("city") or node.get("cityName")
            if isinstance(raw_city, str) and raw_city.strip():
                city_hint = raw_city.strip()[:48]
            name = None
            for key in ("instance", "real", "name", "displayName", "hostname"):
                value = node.get(key)
                if isinstance(value, str):
                    candidate = value.strip().lower()
                    if candidate.endswith(".cg-dialup.net"):
                        candidate = candidate[: -len(".cg-dialup.net")]
                    candidate = re.sub(r"^([a-z0-9]+(?:-[a-z0-9]+)*?)-(\d+)-i(\d+)$", r"\1-s\2-i\3", candidate)
                    try:
                        name = validate_server_selector(candidate)
                        break
                    except ValueError:
                        continue
            if name:
                is_full = str(node.get("full", "0")).strip() == "1"
                users, capacity = _number(node.get("totalusers")), _number(node.get("Max_Users"))
                load = 100.0
                if users is not None and users >= 0 and capacity and capacity > 0:
                    load = max(0.0, min(100.0, 100.0 * users / capacity))
                nospy = is_nospy(name)
                city_value = city_hint or extract_city_slug(name)
                prev = found.get(name)
                if prev is None or (prev["full"] and not is_full) or (prev["full"] == is_full and load < prev["load"]):
                    found[name] = {
                        "name": name,
                        "server": name,
                        "city": city_value,
                        "load": round(load, 1),
                        "full": is_full,
                        "nospy": nospy,
                    }
            stack.extend((value, depth + 1, city_hint) for value in node.values() if isinstance(value, (list, dict)))
    return sorted(found.values(), key=lambda item: (item["full"], item["nospy"], item["load"], item["name"]))


def parse_live_inventory(data, max_items=8192):
    """Collect non-full instance names sorted by (NoSpy, load %, name)."""
    detailed = parse_live_inventory_detailed(data, max_items=max_items)
    return [item["name"] for item in detailed if not item["full"]]


def fetch_country_servers_detailed(country_code, jwt, where):
    """One filters/74 request. Returns (HTTP status, detailed list or None)."""
    cc = validate_country_code(country_code)
    user_id, latitude, longitude = where
    path = (
        f"/my/servers/filters/74?filter_protocol=wireguard&filter_country={cc}"
        f"&filter_user_id={user_id}&filter_user_latitude={latitude}&filter_user_longitude={longitude}"
    )
    res = api_request(
        "GET", path, jwt=jwt, budget=LIVE_INVENTORY_BUDGET_SECONDS, max_bytes=MAX_INVENTORY_RESPONSE_BYTES
    )
    if res.status_code == 401:
        reject_session(jwt, res)
    if res.status_code != 200:
        return res.status_code, None
    try:
        data = json.loads(getattr(res, "_cyberghost_body", b"").decode("utf-8"))
    except (UnicodeError, ValueError):
        return res.status_code, None
    if not isinstance(data, list):
        return res.status_code, None
    detailed = parse_live_inventory_detailed(data)
    non_full = [item for item in detailed if not item["full"]]
    if data and not non_full:
        return res.status_code, None
    return res.status_code, non_full


def fetch_country_servers(country_code, jwt, where):
    """One filters/74 request. Returns (HTTP status, names or None)."""
    status_code, detailed = fetch_country_servers_detailed(country_code, jwt, where)
    if detailed is None:
        return status_code, None
    return status_code, [item["name"] for item in detailed]


def live_server_inventory(country_code, session, detailed=False):
    """CyberGhost's own server list for a country, lowest load first, or None."""
    jwt = (session or {}).get("jwt", "")
    if not session_usable(jwt):
        return None
    cc = validate_country_code(country_code)
    try:
        where = account_location(jwt, use_cache=True)
        if where is None:
            sys.stderr.write("Live server list unavailable (no account location); probing servers instead.\n")
            return None
        if detailed:
            status_code, items = fetch_country_servers_detailed(cc, jwt, where)
            names = [item["name"] for item in items] if items is not None else None
        else:
            status_code, names = fetch_country_servers(cc, jwt, where)
            items = None
    except (OSError, RuntimeError, ValueError) as exc:
        sys.stderr.write(f"Live server list unavailable: {clean_command_error(exc)}\n")
        return None
    if names is None:
        sys.stderr.write(f"Live server list unavailable (HTTP {status_code}); probing servers instead.\n")
        return None
    remember_servers(cc, names, detailed=items)
    if detailed:
        return items or None
    return names or None


def _sync_state_path():
    return os.path.join(invoking_user().pw_dir, SYNC_STATE_RELATIVE_PATH)


def _sync_blocked_until():
    until = _read_server_list(_sync_state_path()).get("blocked_until")
    return until if isinstance(until, (int, float)) and not isinstance(until, bool) else 0


def _block_sync(seconds, now):
    """Remember a backoff so repeated panel opens cannot restart a limited sync."""
    path = _sync_state_path()
    try:
        state = dict(_read_server_list(path))
        state["blocked_until"] = int(now + seconds)
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", dir=os.path.dirname(path), delete=False, prefix=".sync_", encoding="utf-8"
        ) as tf:
            json.dump(state, tf)
            temp_name = tf.name
        os.replace(temp_name, path)
    except OSError:
        pass


def _session_still_current(jwt):
    """Stop syncing once the user logs out or links a different session."""
    try:
        return load_account(None)["jwt"] == jwt
    except (OSError, RuntimeError, configparser.Error):
        return False


def sync_servers(country_codes=None, pace=SYNC_PACE_SECONDS, refresh=SYNC_REFRESH_SECONDS, now=None):
    """Fill the user's cache from their own account with batched disk flushes."""

    def result(synced=0, failed=0, remaining=None, stopped=""):
        return {"synced": synced, "failed": failed, "remaining": remaining, "stopped": stopped}

    try:
        account = load_account(None)
    except (OSError, RuntimeError, configparser.Error):
        return result(stopped="no account")
    jwt = account["jwt"]
    if not session_usable(jwt):
        return result(stopped="no session")
    clock = now if now is not None else time.time()
    if _sync_blocked_until() > clock:
        return result(stopped="backing off")
    lock_path = os.path.join(invoking_user().pw_dir, SYNC_LOCK_RELATIVE_PATH)
    os.makedirs(os.path.dirname(lock_path), mode=0o700, exist_ok=True)
    lock = os.open(lock_path, os.O_RDWR | os.O_CREAT | getattr(os, "O_CLOEXEC", 0), 0o600)
    synced = failed = 0
    pending_batch: dict[str, tuple[list[str], list[dict[str, Any]]]] = {}
    try:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return result(stopped="already running")
        codes = country_codes or sorted(code for code in CITY_MAP if code != "UK")
        cached = _read_server_list(server_cache_path()).get("countries", {})
        todo = []
        for code in codes:
            entry = cached.get(code) if isinstance(cached, dict) else None
            updated = entry.get("updated") if isinstance(entry, dict) else None
            if not isinstance(updated, (int, float)) or clock - updated > refresh:
                todo.append(code)
        if not todo:
            return result(remaining=0)
        try:
            location_status, where = account_location_status(jwt, use_cache=False)
        except (OSError, RuntimeError, ValueError) as exc:
            return result(remaining=len(todo), stopped=clean_command_error(exc))
        if location_status in (401, 429):
            _block_sync(SYNC_BACKOFF_SECONDS[location_status], time.time())
            return result(remaining=len(todo), stopped=f"HTTP {location_status}")
        if where is None:
            return result(remaining=len(todo), stopped="no location")
        for index, code in enumerate(todo):
            if not _session_still_current(jwt):
                remember_servers_batch(pending_batch)
                return result(synced, failed, len(todo) - index, "logged out")
            try:
                status_code, detailed = fetch_country_servers_detailed(code, jwt, where)
            except (OSError, RuntimeError, ValueError):
                status_code, detailed = None, None
            if status_code in (401, 429):
                remember_servers_batch(pending_batch)
                _block_sync(SYNC_BACKOFF_SECONDS[status_code], time.time())
                return result(synced, failed, len(todo) - index, f"HTTP {status_code}")
            if detailed is None:
                failed += 1
            else:
                names = [item["name"] for item in detailed]
                pending_batch[code] = (names, detailed)
                synced += 1
                if len(pending_batch) >= 10:
                    remember_servers_batch(pending_batch)
                    pending_batch.clear()
            print(json.dumps({"progress": index + 1, "total": len(todo), "country": code}), flush=True)
            if index + 1 < len(todo):
                time.sleep(pace)
        remember_servers_batch(pending_batch)
        return result(synced, failed, 0)
    except (OSError, RuntimeError, ValueError) as exc:
        remember_servers_batch(pending_batch)
        return result(synced, failed, None, clean_command_error(exc))
    finally:
        os.close(lock)

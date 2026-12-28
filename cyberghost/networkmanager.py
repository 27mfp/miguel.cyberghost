"""NetworkManager WireGuard tunnel lifecycle, split-tunneling, and 4-pill integrity audit."""

import configparser
import ipaddress
import json
import os
import re
import subprocess
import time
import uuid

from .constants import (
    CYBERGHOST_DEFAULT_DNS,
    CYBERGHOST_DNS_SERVERS,
    DNS_PRESETS,
    DOCKER_CIDR,
    INTERFACE,
    NATIVE_CONNECT_BUDGET_SECONDS,
    NM_CONNECTION_NAME,
    NM_DNS_PRIORITY,
    NM_REQUIRED_PERMISSIONS,
    NM_RULE_PRIO_BYPASS,
    NM_RULE_PRIO_CG_DNS,
    NM_TAILSCALE_TABLE,
    NM_UUID_NAMESPACE,
    NMCLI_NOT_FOUND,
    RFC1918_CIDRS,
    TAILSCALE_CIDR,
    USER_AGENT,
)
from .credentials import load_account, user_config_path, validate_user_config_path
from .http_pool import HttpError, InterfaceBindError, default_pool, probe_interface_bind
from .server_data import remember_last_good
from .server_selection import EndpointUnavailable, KeyExchangeRejected, exchange_wireguard_key, select_native_candidates
from .system import OperationCancelled, clean_command_error, invoking_user, run_bounded, system_binary
from .validation import (
    validate_country_code,
    validate_dns_servers,
    validate_endpoint_host,
    validate_ip,
    validate_port,
    validate_server_selector,
    validate_wireguard_key,
)
from .wireguard import generate_wireguard_keys, wireguard_public_key

NM_SPLIT_ROUTE_TABLE = 51820


def _interface_state(ip_binary):
    """Return True/False/None for present/absent/unknown interface state."""
    try:
        result = run_bounded([ip_binary, "link", "show", INTERFACE], timeout=5, max_output_bytes=8 * 1024)
    except (OSError, subprocess.TimeoutExpired, RuntimeError):
        return None
    if result.returncode == 0:
        return INTERFACE in (result.stdout or "")
    detail = f"{result.stdout or ''}\n{result.stderr or ''}"
    if result.returncode == 1 and re.search(r"does not exist|cannot find|not found|no such device", detail, re.I):
        return False
    return None


class LegacyTunnelError(RuntimeError):
    """An unmanaged cyberghost interface is already active outside NetworkManager."""

    code = "legacy_tunnel"


LEGACY_TUNNEL_MESSAGE = (
    "An unmanaged WireGuard interface named cyberghost is already active. "
    "Disconnect it before using the NetworkManager connection."
)


def connection_uuid():
    """Stable per-user profile id, so every action addresses only our connection."""
    return str(uuid.uuid5(NM_UUID_NAMESPACE, f"miguel.cyberghost:{os.getuid()}"))


def nmcli(args, timeout=15, input_data=None):
    env = dict(os.environ, LC_ALL="C")
    return run_bounded(
        [system_binary("nmcli"), *args],
        timeout=timeout,
        input_data=input_data,
        max_output_bytes=32 * 1024,
        env=env,
    )


def nm_available():
    """NetworkManager (Omarchy's network stack) must be installed and running."""
    try:
        result = nmcli(["-t", "-f", "RUNNING", "general"], timeout=5)
    except (FileNotFoundError, OSError, subprocess.TimeoutExpired, RuntimeError):
        return False
    return result.returncode == 0 and (result.stdout or "").strip() == "running"


def nm_permission():
    """Return yes/auth/no for the least-permitted action this plugin needs."""
    try:
        result = nmcli(["-t", "general", "permissions"], timeout=5)
    except (FileNotFoundError, OSError, subprocess.TimeoutExpired, RuntimeError):
        return ""
    if result.returncode != 0:
        return ""
    values = {}
    for line in (result.stdout or "").splitlines():
        name, _, value = line.partition(":")
        values[name.strip()] = value.strip()
    needed = [values.get(f"org.freedesktop.NetworkManager.{name}", "") for name in NM_REQUIRED_PERMISSIONS]
    for level in ("", "no", "auth"):
        if level in needed:
            return level
    return "yes"


def nm_active_state():
    """Return our connection's active state ("" when inactive); raise when NM is unreadable."""
    result = nmcli(["-t", "-f", "UUID,STATE", "connection", "show", "--active"], timeout=5)
    if result.returncode != 0:
        raise RuntimeError(clean_command_error(result.stderr or result.stdout, "NetworkManager state is unavailable"))
    target = connection_uuid()
    for line in (result.stdout or "").splitlines():
        found_uuid, _, state = line.partition(":")
        if found_uuid == target:
            return state.strip()[:32]
    return ""


def nm_activation_path() -> str:
    """The active instance, not the profile UUID reused across reconnects."""
    try:
        result = nmcli(["-t", "-f", "UUID,STATE,ACTIVE-PATH", "connection", "show", "--active"], timeout=5)
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        return ""
    if result.returncode != 0:
        return ""
    prefix = f"{connection_uuid()}:activated:"
    paths = [line[len(prefix) :] for line in result.stdout.splitlines() if line.startswith(prefix)]
    if len(paths) == 1 and re.fullmatch(r"/org/freedesktop/NetworkManager/ActiveConnection/[0-9]+", paths[0]):
        return paths[0]
    return ""


def nm_profile_exists():
    result = nmcli(["-t", "-f", "UUID", "connection", "show"], timeout=5)
    if result.returncode != 0:
        raise RuntimeError(
            clean_command_error(result.stderr or result.stdout, "NetworkManager profiles are unavailable")
        )
    return connection_uuid() in (result.stdout or "").split()


def nm_state_or_none():
    """Our connection's state, or None when NetworkManager cannot be queried."""
    try:
        return nm_active_state()
    except (FileNotFoundError, OSError, subprocess.TimeoutExpired, RuntimeError):
        return None


def active_wifi_ssid():
    """Read the active Wi-Fi SSID via unprivileged nmcli (empty string when wired/offline)."""
    try:
        result = nmcli(["-t", "-f", "ACTIVE,SSID", "device", "wifi", "list", "--rescan", "no"], timeout=4)
    except (FileNotFoundError, OSError, subprocess.TimeoutExpired, RuntimeError):
        return ""
    if result.returncode != 0:
        return ""
    for line in (result.stdout or "").splitlines():
        active, _, ssid = line.partition(":")
        if active == "yes" and ssid:
            return re.sub(r"\\(.)", r"\1", ssid)[:128]  # terse nmcli escapes ":" and "\\"
    return ""


def legacy_tunnel_active(ip_binary):
    """The interface exists but is not our NetworkManager connection."""
    return _interface_state(ip_binary) is True and not nm_state_or_none()


def nm_remove_profile(ip_binary, *, activation_path=""):
    """Deactivate and delete our profile; return only verified residual problems."""
    target = connection_uuid()
    problems = []
    for verb, timeout in (("down", 20), ("delete", 10)):
        try:
            if activation_path and verb == "down":
                result = nmcli(["connection", "down", "apath", activation_path], timeout=timeout)
                if result.returncode != 0 or nm_active_state():
                    return ["The VPN session changed or could not be deactivated."]
            else:
                result = nmcli(["connection", verb, "uuid", target], timeout=timeout)
        except (OSError, subprocess.TimeoutExpired, RuntimeError) as exc:
            problems.append(f"nmcli connection {verb} failed: {clean_command_error(exc)}")
            if activation_path:
                return problems
            continue
        if result.returncode not in (0, NMCLI_NOT_FOUND):
            problems.append(clean_command_error(result.stderr or result.stdout, f"nmcli connection {verb} failed"))
    try:
        if nm_profile_exists():
            problems.append("the CyberGhost NetworkManager profile is still present")
    except RuntimeError as exc:
        problems.append(str(exc))
    interface_state = _interface_state(ip_binary)
    if interface_state is None:
        problems.append("WireGuard interface state could not be verified")
    elif interface_state:
        problems.append(f"interface {INTERFACE} is still present")
    return problems


def validate_split_cidrs(custom_cidrs):
    """Strictly validate user-supplied IPv4 bypass CIDRs using ipaddress.ip_network."""
    if not custom_cidrs:
        return []
    raw_items = (
        [item.strip() for item in custom_cidrs.split(",") if item.strip()]
        if isinstance(custom_cidrs, str)
        else [str(item).strip() for item in custom_cidrs if str(item).strip()]
    )
    validated = []
    for raw in raw_items[:32]:
        if any(c in raw for c in ("\r", "\n", "\t", " ", ";", "#", "'", '"')):
            raise ValueError(f"Invalid CIDR '{raw}'")
        net = ipaddress.ip_network(raw, strict=False)
        if net.version != 4:
            raise ValueError(f"Split-tunnel bypass only supports IPv4 CIDRs (IPv6 stays trapped): '{raw}'")
        if net.prefixlen == 0:
            raise ValueError("Refusing 0.0.0.0/0 split-tunnel bypass")
        cidr_str = str(net)
        if cidr_str not in validated:
            validated.append(cidr_str)
    return validated


def build_split_tunnel_rules(split_lan=False, split_tailscale=False, split_docker=False, custom_cidrs=None):
    """Build unprivileged NM ipv4.routing-rules keeping CyberGhost DNS inside the tunnel.

    CyberGhost's DNS resolvers (10.0.0.242, 10.0.0.243) live inside 10.0.0.0/8.
    Whenever any bypass rule is enabled, mandatory priority-5255 host rules keep
    both DNS resolvers routed through the WireGuard table before any RFC1918/LAN
    bypass at priority 5265.
    """
    bypass_main: list[str] = []
    if split_lan:
        bypass_main.extend(RFC1918_CIDRS)
    if split_docker and DOCKER_CIDR not in bypass_main:
        bypass_main.append(DOCKER_CIDR)
    for cidr in validate_split_cidrs(custom_cidrs):
        if cidr not in bypass_main:
            bypass_main.append(cidr)

    if not bypass_main and not split_tailscale:
        return []

    rules = [
        f"priority {NM_RULE_PRIO_CG_DNS} to {dns_ip}/32 table {NM_SPLIT_ROUTE_TABLE}"
        for dns_ip in CYBERGHOST_DNS_SERVERS
    ]
    if split_tailscale:
        rules.append(f"priority {NM_RULE_PRIO_BYPASS} to {TAILSCALE_CIDR} table {NM_TAILSCALE_TABLE}")
    for cidr in bypass_main:
        rules.append(f"priority {NM_RULE_PRIO_BYPASS} to {cidr} table main")
    return rules


def resolve_dns_servers(addkey_data, dns_preset="cyberghost", custom_dns=None):
    """Resolve validated DNS servers for the chosen preset (never empty)."""
    preset = str(dns_preset or "cyberghost").strip().lower()
    if preset == "custom":
        return validate_dns_servers(custom_dns, require_nonempty=True)
    if preset in DNS_PRESETS and DNS_PRESETS[preset]:
        return validate_dns_servers(DNS_PRESETS[preset], require_nonempty=True)
    raw_dns = addkey_data["dns_servers"] if "dns_servers" in addkey_data else list(CYBERGHOST_DEFAULT_DNS)
    return validate_dns_servers(raw_dns, require_nonempty=True)


def nm_profile_args(
    peer_ip,
    server_key,
    server_host,
    server_port,
    dns_servers,
    allowed_ips=("0.0.0.0/0", "::/0"),
    *,
    split_lan=False,
    split_tailscale=False,
    split_docker=False,
    custom_cidrs=None,
    persist=False,
):
    """Build `nmcli connection add` arguments. Secrets are never part of argv."""
    valid_peer_ip = validate_ip(peer_ip)
    if ":" in valid_peer_ip:
        raise RuntimeError("CyberGhost returned an IPv6 tunnel address; only IPv4 tunnel addresses are supported")
    valid_server_key = validate_wireguard_key(server_key)
    valid_host = validate_endpoint_host(server_host)
    endpoint_host = f"[{valid_host}]" if ":" in valid_host else valid_host
    valid_port = validate_port(server_port)
    dns = [item.strip() for item in validate_dns_servers(dns_servers, require_nonempty=True).split(",")]
    dns4 = [item for item in dns if ":" not in item]
    dns6 = [item for item in dns if ":" in item]
    routes = [str(ipaddress.ip_network(item)) for item in allowed_ips]
    routing_rules = build_split_tunnel_rules(
        split_lan=split_lan,
        split_tailscale=split_tailscale,
        split_docker=split_docker,
        custom_cidrs=custom_cidrs,
    )

    args = [
        "connection",
        "add",
        # Ephemeral in-memory by default; opt-in persistent NM auto-connect sets save yes.
        "save",
        "yes" if persist else "no",
        "type",
        "wireguard",
        "con-name",
        NM_CONNECTION_NAME,
        "ifname",
        INTERFACE,
        "connection.uuid",
        connection_uuid(),
        "connection.autoconnect",
        "yes" if persist else "no",
        "ipv4.method",
        "manual",
        "ipv4.addresses",
        f"{valid_peer_ip}/32",
        "ipv4.ignore-auto-dns",
        "yes",
        # Link-local IPv6 lets NM install the ::/0 tunnel route, so IPv6 cannot
        # bypass the tunnel even though CyberGhost assigns no IPv6 address.
        "ipv6.method",
        "link-local",
        "ipv6.ignore-auto-dns",
        "yes",
        "wireguard.peers",
        f"{valid_server_key} allowed-ips={';'.join(routes)} endpoint={endpoint_host}:{valid_port} "
        f"persistent-keepalive=25",
    ]
    if routing_rules:
        args += [
            "ipv4.route-table",
            str(NM_SPLIT_ROUTE_TABLE),
            # NetworkManager puts the default route in a table it numbers itself, so the
            # priority-5255 rules need these routes or the queries leave by the LAN.
            "ipv4.routes",
            ", ".join(f"{dns_ip}/32" for dns_ip in CYBERGHOST_DNS_SERVERS),
            "ipv4.routing-rules",
            ", ".join(routing_rules),
        ]
    user = invoking_user().pw_name
    if re.fullmatch(r"[A-Za-z0-9._][A-Za-z0-9._-]*", user):
        args += ["connection.permissions", f"user:{user}"]
    # `~.` plus negative priority makes this link the exclusive DNS route in systemd-resolved.
    for family, servers in (("ipv4", dns4), ("ipv6", dns6)):
        if servers:
            args += [f"{family}.dns", ",".join(servers), f"{family}.dns-search", "~."]
            args += [f"{family}.dns-priority", str(NM_DNS_PRIORITY)]
    return args


def nm_active_key():
    """Private key of the active tunnel, or "" when there is none to keep."""
    if not interface_operstate():
        return ""
    try:
        shown = nmcli(["-s", "-g", "wireguard.private-key", "connection", "show", "uuid", connection_uuid()], timeout=5)
        return validate_wireguard_key(shown.stdout.strip()) if shown.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired, RuntimeError, ValueError):
        return ""


def nm_activate(profile_args, private_key, ip_binary, deadline, *, persist=False):
    """Add, key (via stdin only) and activate the profile; roll back on every failure."""
    target = connection_uuid()
    key = validate_wireguard_key(private_key)
    save_cmd = "save persistent" if persist else "save temporary"
    created = False
    try:
        added = nmcli(profile_args, timeout=15)
        if added.returncode != 0:
            raise RuntimeError(clean_command_error(added.stderr or added.stdout, "Could not create the VPN connection"))
        created = True
        # Private key goes ONLY via scriptable stdin editor, never argv or disk.
        keyed = nmcli(
            ["connection", "edit", "uuid", target],
            timeout=15,
            input_data=f"set wireguard.private-key {key}\n{save_cmd}\nquit\n",
        )
        if keyed.returncode != 0:
            raise RuntimeError("Could not store the WireGuard key in NetworkManager")
        remaining = int(deadline - time.monotonic())
        if remaining <= 2:
            raise RuntimeError("WireGuard connection attempt timed out before activation")
        wait = min(45, remaining - 1)
        activated = nmcli(["--wait", str(wait), "connection", "up", "uuid", target], timeout=wait + 5)
        if activated.returncode != 0:
            raise RuntimeError(
                "NetworkManager could not activate the VPN: "
                + clean_command_error(activated.stderr or activated.stdout, "unknown error")
            )
        if nm_active_state() != "activated" or _interface_state(ip_binary) is not True:
            raise RuntimeError("NetworkManager reported success but the CyberGhost interface is not active")
    except (OperationCancelled, OSError, subprocess.TimeoutExpired, RuntimeError) as exc:
        # A failed add can mean another client already owns this UUID. CLI
        # SIGTERM can also interrupt a successful add before nmcli returns.
        problems = nm_remove_profile(ip_binary) if created or isinstance(exc, OperationCancelled) else []
        message = clean_command_error(exc, "WireGuard activation failed")
        if problems:
            message += f"; rollback incomplete: {'; '.join(problems)}"
        raise RuntimeError(message) from exc


def connect(
    country_code="PT",
    server_type="traffic",
    city=None,
    config_path=None,
    server=None,
    *,
    nospy_only=False,
    exclude_servers=None,
    split_lan=False,
    split_tailscale=False,
    split_docker=False,
    custom_cidrs=None,
    dns_preset="cyberghost",
    custom_dns=None,
    persist=False,
    _retry_activation="",
    _checkpoint=None,
):
    """Roll back cancellation through the entire connection publication boundary."""
    replacement = {"started": False}
    extra_kwargs = {}
    if _retry_activation:
        extra_kwargs["_retry_activation"] = _retry_activation
    if _checkpoint:
        extra_kwargs["_checkpoint"] = _checkpoint
    if nospy_only:
        extra_kwargs["nospy_only"] = nospy_only
    if exclude_servers:
        extra_kwargs["exclude_servers"] = exclude_servers
    if split_lan:
        extra_kwargs["split_lan"] = split_lan
    if split_tailscale:
        extra_kwargs["split_tailscale"] = split_tailscale
    if split_docker:
        extra_kwargs["split_docker"] = split_docker
    if custom_cidrs:
        extra_kwargs["custom_cidrs"] = custom_cidrs
    if dns_preset != "cyberghost":
        extra_kwargs["dns_preset"] = dns_preset
    if custom_dns:
        extra_kwargs["custom_dns"] = custom_dns
    if persist:
        extra_kwargs["persist"] = persist
    try:
        return _connect(country_code, server_type, city, config_path, server, replacement, **extra_kwargs)
    except OperationCancelled as exc:
        if replacement["started"]:
            problems = nm_remove_profile(system_binary("ip"))
            if problems:
                raise RuntimeError("Operation cancelled; rollback incomplete: " + "; ".join(problems)) from exc
        raise


def _connect(
    country_code,
    server_type,
    city,
    config_path,
    server,
    replacement,
    *,
    nospy_only=False,
    exclude_servers=None,
    split_lan=False,
    split_tailscale=False,
    split_docker=False,
    custom_cidrs=None,
    dns_preset="cyberghost",
    custom_dns=None,
    persist=False,
    _retry_activation="",
    _checkpoint=None,
):
    """Negotiate a CyberGhost peer and activate it as an NM WireGuard connection."""
    if os.geteuid() == 0:
        raise RuntimeError("Run CyberGhost as your desktop user; NetworkManager authorizes the connection.")
    deadline = time.monotonic() + NATIVE_CONNECT_BUDGET_SECONDS
    try:
        ip_binary = system_binary("ip")
    except (FileNotFoundError, RuntimeError) as exc:
        raise RuntimeError("iproute2 is required to verify the VPN interface") from exc
    if not nm_available():
        raise RuntimeError("NetworkManager is not running. Omarchy's network stack is required.")
    if legacy_tunnel_active(ip_binary):
        raise LegacyTunnelError(LEGACY_TUNNEL_MESSAGE)

    account = load_account(config_path)
    token, secret = account["token"], account["secret"]
    # A second key on the same server makes it drop the first, cutting the tunnel this exchange runs through.
    current_key = "" if _retry_activation else nm_active_key()
    priv_key, pub_key = (current_key, wireguard_public_key(current_key)) if current_key else generate_wireguard_keys()

    def remove_current():
        problems = nm_remove_profile(ip_binary, activation_path=_retry_activation)
        if problems:
            raise RuntimeError("Cannot replace the existing CyberGhost connection: " + "; ".join(problems))

    if _retry_activation:
        validate_country_code(country_code)
        if server:
            validate_server_selector(server)
        validate_split_cidrs(custom_cidrs)
        resolve_dns_servers({}, dns_preset, custom_dns)
        if nm_activation_path() != _retry_activation:
            raise RuntimeError("The active VPN changed. Check its status before retrying.")
        if _checkpoint:
            _checkpoint("removing")
        remove_current()
    if _checkpoint:
        _checkpoint("removed" if _retry_activation else "preparing")
    checkpoints = {"checkpoint": _checkpoint} if _checkpoint else {}

    def select(excluded):
        selected = select_native_candidates(
            country_code,
            server_type,
            city,
            server,
            session=account,
            nospy_only=nospy_only,
            exclude_servers=excluded,
            switching=bool(_checkpoint and interface_operstate()),
            deadline=deadline,
            **checkpoints,
        )
        if _checkpoint:
            _checkpoint()
        return selected

    def negotiate():
        cc, candidates = select(exclude_servers)
        try:
            return cc, *exchange_wireguard_key(candidates, pub_key, token, secret, cc, deadline, **checkpoints)
        except RuntimeError as first:
            # The remembered server can accept TCP and still refuse keys; select again without it, once.
            if server or len(candidates) != 1:
                raise
            excluded = [*(exclude_servers or ()), candidates[0]]
            try:
                cc, candidates = select(excluded)
                # Selection ignores exclusions that would leave it with nothing.
                left = {str(name).strip().lower().removesuffix(".cg-dialup.net") for name in excluded}
                candidates = [name for name in candidates if name.removesuffix(".cg-dialup.net") not in left]
                if candidates:
                    return cc, *exchange_wireguard_key(candidates, pub_key, token, secret, cc, deadline, **checkpoints)
            except EndpointUnavailable:
                pass  # A server did answer: do not report that none was reachable.
            except RuntimeError:
                if not isinstance(first, KeyExchangeRejected):
                    raise  # Otherwise the refusal says more than the second failure.
            raise

    cc, addkey_data, connected_host = negotiate()

    dns_servers = resolve_dns_servers(addkey_data, dns_preset=dns_preset, custom_dns=custom_dns)
    server_ip = validate_endpoint_host(addkey_data.get("server_ip") or connected_host)
    server_port = validate_port(addkey_data.get("server_port", 1337))
    peer_ip = validate_ip(addkey_data.get("peer_ip", ""))
    server_key = validate_wireguard_key(addkey_data.get("server_key", ""))
    profile_args = nm_profile_args(
        peer_ip,
        server_key,
        server_ip,
        server_port,
        dns_servers,
        split_lan=split_lan,
        split_tailscale=split_tailscale,
        split_docker=split_docker,
        custom_cidrs=custom_cidrs,
        persist=persist,
    )

    if _retry_activation and (nm_profile_exists() or _interface_state(ip_binary) is not False):
        raise RuntimeError("The VPN session changed during retry. Check its status before continuing.")
    if _checkpoint:
        _checkpoint("commit")
    if not _retry_activation:
        remove_current()
    replacement["started"] = True
    nm_activate(profile_args, priv_key, ip_binary, deadline, persist=persist)

    print("VPN connection established.")
    print(f"Connected to {cc} via {connected_host} (IP: {server_ip})")
    remember_last_good(cc, connected_host)
    return {
        "backend": "networkmanager",
        "country": cc,
        "server": connected_host,
        "server_ip": server_ip,
        "protocol": "wireguard",
        "server_type": server_type,
        "dns_preset": dns_preset,
        "persist": bool(persist),
        "split_tunnel": bool(split_lan or split_tailscale or split_docker or custom_cidrs),
    }


def disconnect():
    try:
        ip_binary = system_binary("ip")
    except (FileNotFoundError, RuntimeError) as exc:
        raise RuntimeError("iproute2 is required to verify the VPN interface") from exc
    if legacy_tunnel_active(ip_binary):
        raise LegacyTunnelError(LEGACY_TUNNEL_MESSAGE)
    state = nm_state_or_none()
    if state is None and _interface_state(ip_binary) is False:
        print("No VPN connections found.")
        return {"backend": "networkmanager", "connected": False}
    was_up = bool(state)
    problems = nm_remove_profile(ip_binary)
    if problems:
        raise RuntimeError("Could not verify VPN cleanup: " + "; ".join(problems))
    print("VPN connection terminated." if was_up else "No VPN connections found.")
    return {"backend": "networkmanager", "connected": False}


def interface_counters():
    """Read world-readable kernel counters directly from sysfs (<0.2 ms)."""
    counters = {}
    for name in ("rx_bytes", "tx_bytes"):
        try:
            with open(f"/sys/class/net/{INTERFACE}/statistics/{name}", encoding="ascii") as stream:
                value = stream.read(32).strip()
        except OSError:
            continue
        if value.isdigit():
            counters[name] = int(value)
    return counters


def interface_operstate():
    """Read kernel operstate directly from sysfs without spawning a subprocess."""
    try:
        with open(f"/sys/class/net/{INTERFACE}/operstate", encoding="ascii") as stream:
            return stream.read(32).strip()
    except OSError:
        return ""


def format_bytes(count):
    value = float(count)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if value < 1024 or unit == "GiB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.2f} {unit}"
        value /= 1024
    return f"{count} B"


def nm_endpoint():
    try:
        result = nmcli(["-g", "wireguard.peers", "connection", "show", "uuid", connection_uuid()], timeout=5)
    except (FileNotFoundError, OSError, subprocess.TimeoutExpired, RuntimeError):
        return ""
    match = re.search(r"endpoint=(\S+)", result.stdout or "") if result.returncode == 0 else None
    return match.group(1).replace("\\:", ":")[:64] if match else ""


def fetch_public_ip_info(timeout=5.0, *, bind_interface=None):
    """Fetch observed egress IPv4 metadata using 100% stdlib HTTPS (ipwho.is -> ipify fallback).

    When ``bind_interface`` is provided, both lookups enforce ``SO_BINDTODEVICE`` over IPv4
    and raise ``InterfaceBindError`` rather than falling back to the ordinary system route.
    """
    if bind_interface is not None:
        probe_interface_bind(bind_interface)

    pool = default_pool()
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    try:
        res = pool.request(
            "GET",
            "https://ipwho.is/?type=ipv4",
            headers=headers,
            timeout=(min(3.0, timeout), timeout),
            max_bytes=8192,
            reuse=False,
            bind_interface=bind_interface,
            ipv4_only=True,
        )
        if res.status_code == 200:
            data = json.loads(res._cyberghost_body.decode("utf-8"))
            if isinstance(data, dict) and data.get("success") is not False and data.get("ip"):
                ip = validate_ip(str(data["ip"]))
                raw_conn = data.get("connection")
                conn = raw_conn if isinstance(raw_conn, dict) else {}
                cc = str(data.get("country_code") or "").strip().upper()
                return {
                    "ip": ip,
                    "city": str(data.get("city") or "").strip()[:64],
                    "country": cc if re.fullmatch(r"[A-Z]{2}", cc) else "",
                    "org": str(conn.get("org") or conn.get("isp") or data.get("org") or "").strip()[:128],
                    "source": "ipwho.is",
                }
    except InterfaceBindError:
        raise
    except (HttpError, OSError, RuntimeError, ValueError):
        pass

    try:
        res = pool.request(
            "GET",
            "https://api.ipify.org?format=json",
            headers=headers,
            timeout=(min(3.0, timeout), timeout),
            max_bytes=2048,
            reuse=False,
            bind_interface=bind_interface,
            ipv4_only=True,
        )
        if res.status_code == 200:
            data = json.loads(res._cyberghost_body.decode("utf-8"))
            if isinstance(data, dict) and data.get("ip"):
                return {
                    "ip": validate_ip(str(data["ip"])),
                    "city": "",
                    "country": "",
                    "org": "",
                    "source": "ipify",
                }
    except InterfaceBindError:
        raise
    except (HttpError, OSError, RuntimeError, ValueError):
        pass
    return None


def _global_dns_via_tunnel(resolvectl, ip_bin):
    """Check resolved's default upstream routes, not domain-specific split DNS."""
    result = run_bounded([resolvectl, "--json=short", "status"], timeout=3, max_output_bytes=65536)
    if result.returncode:
        return False
    entries = json.loads(result.stdout)
    if not isinstance(entries, list) or not all(isinstance(item, dict) for item in entries):
        return False
    global_config = [item for item in entries if "ifindex" not in item]
    if len(global_config) != 1 or global_config[0].get("resolvConfMode") != "stub":
        return False
    for link in entries:
        if "ifindex" not in link:
            continue
        if link.get("defaultRoute") is not False:
            return False
        if any(domain.get("name") == "." for domain in link.get("searchDomains", [])):
            return False
    servers = global_config[0].get("servers")
    if not isinstance(servers, list) or not 1 <= len(servers) <= 8:
        return False
    deadline = time.monotonic() + 3
    for server in servers:
        if server.get("ifindex") or server.get("accessible") is False:
            return False
        packed = server.get("address")
        if (
            not isinstance(packed, list)
            or len(packed) not in (4, 16)
            or not all(type(octet) is int for octet in packed)
        ):
            return False
        address = ipaddress.ip_address(bytes(packed))
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        route = run_bounded([ip_bin, "-j", "route", "get", str(address)], timeout=remaining, max_output_bytes=8192)
        if route.returncode or json.loads(route.stdout)[0].get("dev") != INTERFACE:
            return False
    return True


def run_integrity_audit(expected_country="", cached_ip_info=None, fetch_ip=False):
    """Unprivileged 4-pill integrity check without external IP lookups.

    Checks:
      1. IPv4 default route (`ip -j route get 1.1.1.1`) -> dev == cyberghost
      2. IPv6 trap (`ip -j -6 route get 2606:4700:4700::1111`) -> dev == cyberghost or unreachable
      3. VPN DNS routing domain or verified routes to all global default resolvers
      4. Egress exit check -> observed public IP country matches expected country
    """
    ip_bin = None
    try:
        ip_bin = system_binary("ip")
    except (FileNotFoundError, RuntimeError):
        pass

    # 1. IPv4 Route
    route_ok = False
    route_dev = ""
    if ip_bin:
        try:
            r4 = run_bounded([ip_bin, "-j", "route", "get", "1.1.1.1"], timeout=3, max_output_bytes=8192)
            if r4.returncode == 0:
                parsed = json.loads(r4.stdout or "[]")
                if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict):
                    route_dev = str(parsed[0].get("dev") or "")
                    route_ok = route_dev == INTERFACE
        except (OSError, subprocess.TimeoutExpired, RuntimeError, ValueError):
            pass

    # 2. IPv6 Trapped
    ipv6_ok = False
    ipv6_dev = ""
    if ip_bin:
        try:
            r6 = run_bounded(
                [ip_bin, "-j", "-6", "route", "get", "2606:4700:4700::1111"], timeout=3, max_output_bytes=8192
            )
            if r6.returncode != 0:
                # No external IPv6 route = cannot leak over IPv6.
                ipv6_ok = True
                ipv6_dev = "blocked"
            else:
                parsed6 = json.loads(r6.stdout or "[]")
                if isinstance(parsed6, list) and parsed6 and isinstance(parsed6[0], dict):
                    ipv6_dev = str(parsed6[0].get("dev") or "")
                    ipv6_ok = ipv6_dev == INTERFACE
        except (OSError, subprocess.TimeoutExpired, RuntimeError, ValueError):
            pass

    # 3. NetworkManager's global DNS settings can override the VPN's ~. domain.
    dns_mode = "unknown"
    dns_ok = False
    dns_detail = ""
    try:
        resolvectl = system_binary("resolvectl")
        rd = run_bounded([resolvectl, "status", INTERFACE], timeout=3, max_output_bytes=16384)
        if rd.returncode == 0:
            text = rd.stdout or ""
            dns_ok = "~." in text.split()
            m = re.search(r"Current DNS Server:\s*([^\s#%]+)", text)
            dns_detail = m.group(1) if m else ("~." if dns_ok else "no ~.")
            if dns_ok:
                dns_mode = "link"
                if m:
                    dns_ok = False  # until its route is verified
                    rs = run_bounded([str(ip_bin), "-j", "route", "get", dns_detail], timeout=3, max_output_bytes=8192)
                    dns_ok = rs.returncode == 0 and json.loads(rs.stdout)[0].get("dev") == INTERFACE
            elif ip_bin and _global_dns_via_tunnel(resolvectl, ip_bin):
                dns_mode = "global"
                dns_detail = "global"
                dns_ok = True
    except (OSError, subprocess.TimeoutExpired, RuntimeError, ValueError, TypeError, LookupError, AttributeError):
        pass

    # 4. Egress exit country (strictly local evaluation against cached IP observation;
    # external IP lookups are never performed implicitly during integrity audits).
    exit_info = cached_ip_info if isinstance(cached_ip_info, dict) else {}
    exit_country = str(exit_info.get("country") or "").strip().upper()
    exp = str(expected_country or "").strip().upper()
    if exp == "UK":
        exp = "GB"
    exit_checked = bool(exit_country)
    exit_ok = exit_checked and (not exp or exit_country == exp)

    return {
        "ok": route_ok and ipv6_ok and dns_ok and (exit_ok if exit_checked else True),
        "route": {"ok": route_ok, "dev": route_dev or "none"},
        "ipv6": {"ok": ipv6_ok, "dev": ipv6_dev or "none"},
        "dns": {"ok": dns_ok, "server": dns_detail, "mode": dns_mode},
        "exit": {
            "ok": exit_ok,
            "checked": exit_checked,
            "country": exit_country,
            "expected": exp,
            "ip": str(exit_info.get("ip") or ""),
        },
        "checked_at": int(time.time()),
    }


def status_dict():
    """Return structured status dictionary."""
    state = nm_state_or_none() or ""
    link = _interface_state(system_binary("ip"))
    if state:
        backend = "networkmanager"
    elif link is True:
        backend = "legacy"
    else:
        backend = None
    connected = state == "activated" or backend == "legacy"
    result = {
        "connected": connected,
        "backend": backend,
        "state": state,
        "interface": INTERFACE if backend else None,
    }
    if state == "activated":
        counters = interface_counters()
        result.update(counters)
        if "rx_bytes" in counters and "tx_bytes" in counters:
            result["transfer"] = (
                f"{format_bytes(counters['rx_bytes'])} received, {format_bytes(counters['tx_bytes'])} sent"
            )
        endpoint = nm_endpoint()
        if endpoint:
            result["endpoint"] = endpoint
    return result


def status(as_json=False):
    result = status_dict()
    backend = result["backend"]
    connected = result["connected"]
    state = result["state"]

    if as_json:
        print(json.dumps(result))
    elif backend == "legacy":
        print("VPN connection found (unmanaged interface).")
    elif connected:
        print("VPN connection found.")
        print(f"Interface: {INTERFACE}")
        for key in ("endpoint", "transfer"):
            if key in result:
                print(f"  {key}: {result[key]}")
    elif state:
        print(f"VPN connection {state}.")
    else:
        print("No VPN connections found.")


def logout():
    """Forget this plugin's device credentials, disconnecting our tunnel first."""
    if os.geteuid() == 0:
        raise RuntimeError("Run CyberGhost as your desktop user.")
    disconnected = False
    if nm_available():
        ip_binary = system_binary("ip")
        if legacy_tunnel_active(ip_binary):
            raise LegacyTunnelError(LEGACY_TUNNEL_MESSAGE)
        if nm_active_state() or nm_profile_exists():
            disconnected = disconnect()["connected"] is False
    path = validate_user_config_path(user_config_path())
    try:
        os.unlink(path)
        removed = True
    except FileNotFoundError:
        removed = False
    except OSError as exc:
        raise RuntimeError(f"Could not remove {path}: {exc}") from exc
    try:
        remaining = load_account(None)["source"]
    except (OSError, RuntimeError, configparser.Error):
        remaining = ""
    print("Logged out." if removed else "No plugin account was linked.")
    return {"logged_out": removed, "disconnected": disconnected, "connected": False, "remaining_source": remaining}

"""Release constants and the CyberGhost country/city tables.

These tables are also represented in ``Countries.js`` for the QML selector;
``tests/test_contracts.py`` enforces that both sides stay in sync. Changing a
country here without updating the frontend (or vice versa) fails the suite.
"""

import os
import uuid

INTERFACE = "cyberghost"
NM_CONNECTION_NAME = "CyberGhost VPN"
# Fixed namespace for the per-user profile UUID (see connection_uuid()).
NM_UUID_NAMESPACE = uuid.UUID("0b5c3f7e-9a61-4d2e-8f3b-6c1d2a7e4b90")
NM_DNS_PRIORITY = -50
NM_REQUIRED_PERMISSIONS = ("network-control", "settings.modify.own")
NMCLI_NOT_FOUND = 10
PLUGIN_VERSION = "2.0.1"
MAX_CONFIG_BYTES = 64 * 1024
MAX_HTTP_RESPONSE_BYTES = 64 * 1024
MAX_SUBPROCESS_INPUT_BYTES = 64 * 1024
MAX_SUBPROCESS_OUTPUT_BYTES = 64 * 1024
NATIVE_CONNECT_BUDGET_SECONDS = 120
ACCOUNT_API_BUDGET_SECONDS = 30
ACCOUNT_LOCATION_TTL_SECONDS = 15 * 60
MAX_NATIVE_CANDIDATES = 12
HEDGED_ADDKEY_STAGGER_SECONDS = 0.25
ACTIONS = {"connect", "disconnect", "logout"}

# CyberGhost DNS servers live inside 10.0.0.0/8. Any RFC1918 LAN split-tunnel
# bypass MUST keep these two /32 hosts pinned inside the WireGuard tunnel at a
# higher rule priority than the LAN bypass rules.
CYBERGHOST_DNS_SERVERS = ("10.0.0.243", "10.0.0.242")
CYBERGHOST_DEFAULT_DNS = ("10.0.0.243", "10.0.0.242", "1.1.1.1")
NM_RULE_PRIO_CG_DNS = 5255
NM_RULE_PRIO_BYPASS = 5265
NM_RULE_PRIO_TAILSCALE = 5270
NM_TAILSCALE_TABLE = 52
RFC1918_CIDRS = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
TAILSCALE_CIDR = "100.64.0.0/10"
DOCKER_CIDR = "172.17.0.0/16"

DNS_PRESETS = {
    "cyberghost": (),  # Use the servers returned by /addKey (default: 10.0.0.243, 10.0.0.242, 1.1.1.1)
    "quad9": ("9.9.9.9", "149.112.112.112"),
    "mullvad": ("194.242.2.4",),
    "cloudflare": ("1.1.1.2", "1.0.0.2"),
}

# CyberGhost account/device API — endpoints and the app key below are the same
# ones embedded in the official cyberghostvpn CLI (verified against its 1.4.1 build).
API_BASE = "https://v2-api.cyberghostvpn.com/v2"
DEFAULT_API_KEY = "QzgDsDNUXlgF9jehkTHHtBJwwI4RyInkZQDRJfLyz"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/69.0.3497.100 Safari/537.36"
)

# Country Code -> Primary CyberGhost city slug.
# Mirrors the country list in Countries.js — keep both in sync
# (tests/test_validation.py enforces coverage). A wrong/unknown slug fails
# cleanly with a connection error, it can never connect somewhere else.
CITY_MAP = {
    "AD": "andorra",
    "AE": "dubai",
    "AL": "tirana",
    "AM": "yerevan",
    "AR": "buenosaires",
    "AT": "vienna",
    "AU": "sydney",
    "BA": "sarajevo",
    "BD": "dhaka",
    "BE": "brussels",
    "BG": "sofia",
    "BO": "lapaz",
    "BR": "saopaulo",
    "BS": "nassau",
    "BY": "minsk",
    "CA": "montreal",
    "CH": "zurich",
    "CL": "santiago",
    "CN": "hongkong",
    "CO": "bogota",
    "CR": "sanjose",
    "CY": "nicosia",
    "CZ": "prague",
    "DE": "frankfurt",
    "DK": "copenhagen",
    "DO": "santodomingo",
    "DZ": "algiers",
    "EC": "quito",
    "EE": "tallinn",
    "EG": "cairo",
    "ES": "madrid",
    "FI": "helsinki",
    "FR": "paris",
    "GB": "london",
    "UK": "london",  # legacy alias
    "GE": "tbilisi",
    "GL": "nuuk",
    "GR": "athens",
    "GT": "guatemalacity",
    "HK": "hongkong",
    "HR": "zagreb",
    "HU": "budapest",
    "ID": "jakarta",
    "IE": "dublin",
    "IL": "telaviv",
    "IM": "douglas",
    "IN": "mumbai",
    "IR": "tehran",
    "IS": "reykjavik",
    "IT": "milan",
    "JP": "tokyo",
    "KE": "nairobi",
    "KH": "phnompenh",
    "KR": "seoul",
    "KZ": "almaty",
    "LA": "vientiane",
    "LI": "vaduz",
    "LK": "colombo",
    "LT": "vilnius",
    "LU": "luxembourg",
    "LV": "riga",
    "MA": "casablanca",
    "MC": "monaco",
    "MD": "chisinau",
    "ME": "podgorica",
    "MK": "skopje",
    "MT": "valletta",
    "MX": "mexicocity",
    "MY": "kualalumpur",
    "NG": "lagos",
    "NL": "amsterdam",
    "NO": "oslo",
    "NZ": "auckland",
    "PA": "panamacity",
    "PH": "manila",
    "PK": "karachi",
    "PL": "warsaw",
    "PT": "lisbon",
    "QA": "doha",
    "RO": "bucharest",
    "RS": "belgrade",
    "SA": "riyadh",
    "SE": "stockholm",
    "SG": "singapore",
    "SI": "ljubljana",
    "SK": "bratislava",
    "TH": "bangkok",
    "TR": "istanbul",
    "TW": "taipei",
    "UA": "kyiv",
    "US": "newyork",
    "UY": "montevideo",
    "VE": "caracas",
    "VN": "hanoi",
    "ZA": "johannesburg",
}

DIALUP_CITY_MAP = {
    **CITY_MAP,
    "UA": "kiev",
    "IT": "milano",
    "IL": "jerusalem",
    "KZ": "astana",
    "MA": "rabat",
    "BA": "travnik",
    "CN": "shenzhen",
}

DIALUP_RACKS = tuple(range(401, 421))
DIALUP_INSTANCES = ("01", "02", "03")
ENDPOINT_PROBE_BUDGET_SECONDS = 4.0
ENDPOINT_PROBE_TIMEOUT_SECONDS = 2.5
ENDPOINT_PROBE_GRACE_SECONDS = 1.0
LIVE_INVENTORY_BUDGET_SECONDS = 6
SERVER_CACHE_RELATIVE_PATH = os.path.join(".cache", "cyberghost", "servers.json")
SYNC_LOCK_RELATIVE_PATH = os.path.join(".cache", "cyberghost", "sync.lock")
SYNC_PACE_SECONDS = 5
SYNC_REFRESH_SECONDS = 7 * 86400
SYNC_STATE_RELATIVE_PATH = os.path.join(".cache", "cyberghost", "sync-state.json")
LIFECYCLE_LOCK_RELATIVE_PATH = os.path.join(".cache", "cyberghost", "lifecycle.lock")
LIFECYCLE_LOCK_WAIT_SECONDS = 30
SYNC_BACKOFF_SECONDS = {429: 15 * 60, 401: 60 * 60}
MAX_SERVER_LIST_BYTES = 2 * 1024 * 1024
PROBE_SAMPLE_SIZE = 48
PROBE_SAMPLE_ROUNDS = 3
# Loads reported by the optional vendor CLI, reused by a connect soon after the panel opens.
VENDOR_INVENTORY_TTL_SECONDS = 300
# A provider that just failed usually fails again; do not make Connect wait for it twice.
VENDOR_FAILURE_TTL_SECONDS = 30
VENDOR_TIMEOUT_SECONDS = 5
MAX_INVENTORY_RESPONSE_BYTES = 4 * 1024 * 1024

_HANDSHAKE_UNITS = {"second": 1, "minute": 60, "hour": 3600, "day": 86400}

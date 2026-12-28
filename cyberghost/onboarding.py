"""Onboarding: native account linking and readiness reporting (100% stdlib)."""

import configparser
import json
import os
import socket
import sys

from .constants import PLUGIN_VERSION
from .credentials import (
    cli_account_configured,
    load_account,
    validate_user_config_path,
    write_user_config,
)
from .networkmanager import _interface_state, nm_active_state, nm_available, nm_permission
from .server_data import account_user_id, session_usable
from .system import (
    lifecycle_lock,
    response_json,
    system_binary,
    system_binary_available,
)
from .transport import api_request, build_device_payload, build_login_payload


def register(config_path=None, username=None, password=None):
    """Serialize account publication with connect, disconnect and logout."""
    try:
        with lifecycle_lock():
            if username is not None or password is not None:
                return _register(config_path, username_arg=username, password_arg=password)
            return _register(config_path)
    finally:
        os.environ.pop("CG_USERNAME", None)
        os.environ.pop("CG_PASSWORD", None)


def _register(config_path=None, username_arg=None, password_arg=None):
    """Link a CyberGhost account natively — zero third-party dependencies.

    Credentials come from explicit arguments (daemon stdin JSON), CG_USERNAME/
    CG_PASSWORD env vars, stdin JSON line, or interactive prompts. Env vars are
    popped immediately so they never outlive this call.
    """
    import getpass

    env_username = os.environ.pop("CG_USERNAME", "")
    env_password = os.environ.pop("CG_PASSWORD", "")
    username = (username_arg or env_username or "").strip()[:256]
    password = (password_arg or env_password or "")[:256]
    try:
        target = validate_user_config_path(config_path)
        if os.path.basename(target) == "config.ini":
            raise RuntimeError(
                "Native registration cannot overwrite the vendor CLI config. Use ~/.cyberghost/native.ini."
            )
        state = nm_active_state()
        link = _interface_state(system_binary("ip"))
        if link is None:
            raise RuntimeError("Could not verify VPN state. Recheck setup before linking an account.")
        if state or link:
            raise RuntimeError("Disconnect the VPN before linking or refreshing your CyberGhost account.")
        if not username or not password:
            try:
                if not sys.stdin.isatty():
                    credentials_line = sys.stdin.readline(4096)
                    if credentials_line:
                        credentials = json.loads(credentials_line)
                        username = username or str(credentials.get("username", "")).strip()[:256]
                        password = password or str(credentials.get("password", ""))[:256]
            except (OSError, UnicodeError, json.JSONDecodeError, AttributeError):
                pass
        if not username or not password:
            username = username or input("CyberGhost username: ").strip()[:256]
            password = password or getpass.getpass("CyberGhost password: ")[:256]
        if not username or not password:
            raise RuntimeError("Username and password are required.")
        device_name = (os.environ.get("CG_DEVICE_NAME") or socket.gethostname() or "linux-app").strip()[
            :64
        ] or "linux-app"

        print("Authenticating ...")
        res = api_request("POST", "/my/account/jwt?language=en", build_login_payload(username, password))
        if res.status_code != 200:
            raise RuntimeError(
                f"Authentication failed (HTTP {res.status_code}). Check your CyberGhost account credentials."
            )
        jwt = response_json(res).get("jwt")
        if not jwt:
            raise RuntimeError("Authentication response did not contain a session token.")

        print(f"Registering device '{device_name}' ...")
        res = api_request("POST", "/my/devices", build_device_payload(device_name), jwt=jwt)
        if res.status_code != 201:
            detail = ""
            try:
                body = response_json(res)
                detail = str(body.get("errorMessage") or body.get("errorCode") or "")[:256]
            except (RuntimeError, TypeError, ValueError, UnicodeError):
                pass
            raise RuntimeError(f"Device registration failed (HTTP {res.status_code}). {detail}".strip())
        device = response_json(res)
        if not device.get("token"):
            raise RuntimeError("Device registration response missing token.")

        session = {"jwt": jwt}
        write_user_config(target, username, device_name, device, session=session)
        user_id = account_user_id(jwt)
        if user_id:
            session["user_id"] = user_id
            try:
                write_user_config(target, username, device_name, device, session=session)
            except (OSError, RuntimeError):
                print("Optional account metadata could not be saved; device credentials are already stored.")
        print(f"Account linked. Device credentials stored in {target}")
        return {"ok": True, "account": username, "source": "native"}
    finally:
        username = ""
        password = ""
        env_username = ""
        env_password = ""
        os.environ.pop("CG_USERNAME", None)
        os.environ.pop("CG_PASSWORD", None)


def check_dict():
    """Return onboarding readiness dictionary (fast, zero third-party deps)."""
    permission = nm_permission()
    result = {
        # A permission answer already proves NetworkManager is running.
        "nm": bool(permission) or nm_available(),
        "nm_permission": permission,
        # v2.0 uses 100% Python stdlib — always ready with zero external packages.
        "requests": True,
        "cli": system_binary_available("cyberghostvpn"),
        "cli_configured": cli_account_configured(),
        "credentials": False,
        "account": "",
        "account_source": "",
        "server_list": "",
        "legacy_helper": False,
        "legacy_polkit_rule": False,
        "plugin_version": PLUGIN_VERSION,
    }
    try:
        account = load_account(None)
        result.update(credentials=True, account=account["username"], account_source=account["source"])
        result["server_list"] = "live" if session_usable(account["jwt"]) else "probe"
    except (OSError, RuntimeError, configparser.Error):
        pass
    return result


def check():
    """Report onboarding readiness as JSON (fast, no heavy imports)."""
    print(json.dumps(check_dict()))

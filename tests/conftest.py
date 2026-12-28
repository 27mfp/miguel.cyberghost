"""Suite-wide isolation: tests must never read the developer's real account."""

import pwd

import pytest


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    # The runner locates ~/.cyberghost through pwd (not $HOME), so redirect
    # that lookup for every runner instance the test modules load.
    import sys

    real = pwd.getpwuid

    def fake(uid):
        entry = real(uid)
        return pwd.struct_passwd((entry.pw_name, "x", entry.pw_uid, entry.pw_gid, "", str(tmp_path), "/bin/sh"))

    monkeypatch.setattr(pwd, "getpwuid", fake)
    monkeypatch.delenv("CYBERGHOST_CONFIG", raising=False)
    mod = sys.modules.get("cyberghost.server_data")
    if mod is not None and hasattr(mod, "clear_memory_caches"):
        mod.clear_memory_caches()
    vendor = sys.modules.get("cyberghost.vendor")
    if vendor is not None:
        vendor._RECENT_SERVERS.clear()
    return tmp_path

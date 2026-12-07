"""CyberGhost VPN backend, split by responsibility.

The public surface is the historical ``cyberghost_runner`` module surface: the
package delegates reads and attribute patches to the submodules below, so
existing CLI, daemon and test call sites keep working unchanged.
"""

import sys

from . import (
    cli,
    constants,
    credentials,
    http_pool,
    networkmanager,
    onboarding,
    server_data,
    server_selection,
    system,
    transport,
    validation,
    vendor,
    wireguard,
)
from ._compat import LIVE_STATE_NAMES, install

_compat_submodules = (
    constants,
    system,
    validation,
    http_pool,
    transport,
    wireguard,
    credentials,
    vendor,
    server_data,
    server_selection,
    networkmanager,
    onboarding,
    cli,
)

__all__ = sorted(
    {
        name
        for module in _compat_submodules
        for name in vars(module)
        if not (name.startswith("__") and name.endswith("__"))
    }
    | set(LIVE_STATE_NAMES)
)

install(sys.modules[__name__], _compat_submodules)

"""Compatibility facade for the historical single-module runner."""

import types

_SKIP_PREFIX = "__"

# Rebound (not mutated) module state: never snapshot these on a facade.
LIVE_STATE_NAMES = frozenset(
    {
        "_ACCOUNT_LOCATION_CACHE",
        "_SERVER_CACHE_MEMORY",
    }
)


class CompatModule(types.ModuleType):
    """A module that reads and writes through to its owning submodules."""

    def __getattr__(self, name):
        for module in self.__dict__.get("_compat_submodules", ()):
            if name in module.__dict__:
                return module.__dict__[name]
        raise AttributeError(f"module {self.__name__!r} has no attribute {name!r}")

    def __setattr__(self, name, value):
        if name.startswith(_SKIP_PREFIX) and name.endswith(_SKIP_PREFIX):
            super().__setattr__(name, value)
            return
        owners = [module for module in self.__dict__.get("_compat_submodules", ()) if name in module.__dict__]
        for module in owners:
            setattr(module, name, value)
        if owners and name not in self.__dict__:
            return
        super().__setattr__(name, value)


def install(module, submodules, live_state=LIVE_STATE_NAMES):
    """Copy the submodule surface onto *module* and enable patch forwarding."""
    namespace = module.__dict__
    for submodule in submodules:
        for name, value in vars(submodule).items():
            if name.startswith(_SKIP_PREFIX) and name.endswith(_SKIP_PREFIX):
                continue
            if name in live_state:
                continue
            namespace[name] = value
    namespace["_compat_submodules"] = tuple(submodules)
    module.__class__ = CompatModule

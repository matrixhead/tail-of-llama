from __future__ import annotations

import warnings
from importlib.metadata import entry_points
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class Plugin(Protocol):
    NAME: str


def discover() -> dict[str, type]:
    from llama_prefix_cache.client import Client
    from llama_prefix_cache.store import StorePlugin

    kinds: dict[str, type] = {
        "llama_prefix_cache.clients": Client,
        "llama_prefix_cache.stores": StorePlugin,
    }
    found: dict[str, type] = {}
    for group, base in kinds.items():
        for ep in entry_points(group=group):
            try:
                found[ep.name] = _check(ep.name, ep.load(), base)
            except Exception as exc:
                warnings.warn(f"skipping {ep.name!r}: {exc}", stacklevel=2)
    return found


def load(name: str) -> type:
    try:
        return discover()[name]
    except KeyError:
        raise LookupError(f"unknown plugin {name!r}") from None


def _check(name: str, obj: Any, base: type) -> type:
    if not isinstance(obj, type):
        raise TypeError(f"{name!r} is not a {base.__name__}")
    try:
        subclass = issubclass(obj, base)
    except TypeError:
        subclass = base in obj.__mro__
    if not subclass:
        raise TypeError(f"{name!r} is not a {base.__name__}")
    if getattr(obj, "NAME", None) != name:
        raise TypeError(f"{name!r} declares NAME={getattr(obj, 'NAME', None)!r}")
    return obj

from __future__ import annotations

import importlib
import sys
import warnings
from dataclasses import dataclass
from importlib.metadata import entry_points
from pathlib import Path
from types import ModuleType
from typing import Any


@dataclass(frozen=True)
class PluginFailed:
    name: str
    exc: Exception


class Plugin:
    NAME: str


def discover() -> dict[str, type]:
    from tail_of_the_llama.client import Client
    from tail_of_the_llama.store import StorePlugin

    kinds: dict[str, type] = {
        "tail_of_the_llama.clients": Client,
        "tail_of_the_llama.stores": StorePlugin,
    }
    found: dict[str, type] = {}
    for group, base in kinds.items():
        for ep in entry_points(group=group):
            try:
                found[ep.name] = _check(ep.name, ep.load(), base)
            except Exception as exc:
                warnings.warn(f"skipping {ep.name!r}: {exc}", stacklevel=2)
    plugins_dir = Path.cwd() / "plugins"
    if plugins_dir.is_dir():
        sys.path.insert(0, str(plugins_dir))
        try:
            local: set[str] = set()
            for child in sorted(plugins_dir.iterdir()):
                if (
                    not child.is_dir()
                    or not (child / "__init__.py").is_file()
                    or not child.name.isidentifier()
                ):
                    continue
                if child.name in sys.stdlib_module_names:
                    warnings.warn(
                        f"skipping {child.name!r}: shadows a standard library module",
                        stacklevel=2,
                    )
                    continue
                try:
                    module = importlib.import_module(child.name)
                    if Path(module.__file__ or "").resolve() != (child / "__init__.py").resolve():
                        raise TypeError(f"{child.name!r} resolved outside {plugins_dir}")
                    cls = _find_plugin(module)
                    if cls.NAME.replace("-", "_") != child.name:
                        raise TypeError(f"{child.name!r} declares NAME={cls.NAME!r}")
                    if cls.NAME in local:
                        warnings.warn(
                            f"skipping {child.name!r}: duplicate plugin {cls.NAME!r}",
                            stacklevel=2,
                        )
                        continue
                    local.add(cls.NAME)
                    found[cls.NAME] = _check(cls.NAME, cls, Plugin)
                except Exception as exc:
                    warnings.warn(f"skipping {child.name!r}: {exc}", stacklevel=2)
        finally:
            sys.path.remove(str(plugins_dir))
    return found


def load(name: str) -> type:
    try:
        return discover()[name]
    except KeyError:
        raise LookupError(f"unknown plugin {name!r}") from None


def _find_plugin(module: ModuleType) -> type[Plugin]:
    candidates: dict[str, type[Plugin]] = {}
    for obj in vars(module).values():
        if isinstance(obj, type) and issubclass(obj, Plugin):
            plugin_name = getattr(obj, "NAME", None)
            if plugin_name and obj.__module__.startswith(module.__name__):
                if plugin_name in candidates and candidates[plugin_name] is not obj:
                    raise TypeError(f"{module.__name__!r} defines multiple plugins")
                candidates[plugin_name] = obj
    if len(candidates) != 1:
        raise TypeError(f"{module.__name__!r} does not define exactly one plugin")
    return next(iter(candidates.values()))


def _check(name: str, obj: Any, base: type) -> type:
    if not isinstance(obj, type):
        raise TypeError(f"{name!r} is not a {base.__name__}")
    if not issubclass(obj, base):
        raise TypeError(f"{name!r} is not a {base.__name__}")
    if getattr(obj, "NAME", None) != name:
        raise TypeError(f"{name!r} declares NAME={getattr(obj, 'NAME', None)!r}")
    return obj

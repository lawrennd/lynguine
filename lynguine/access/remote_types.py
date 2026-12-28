"""Remote materialise type registry (CIP-0038).

Builtin ``remote.type`` values (``url``, ``github``, ``data_resources``)
stay in ``download.materialise``. Packages outside lynguine register extra
file-producing remotes with ``register_remote_type``. This is the
materialise sibling of CIP-0019 ``register_io_type``.

Do not import this module for its side effects from ``import lynguine``.
Entry points in group ``lynguine.remote_types`` load only when a matching
``remote.type`` is requested and is not already registered.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ..config.context import Context
from ..log import Logger

ctxt = Context()
log = Logger(
    name=__name__,
    level=ctxt._data["logging"]["level"],
    filename=ctxt._data["logging"]["filename"],
)

ENTRY_POINT_GROUP = "lynguine.remote_types"

RESERVED_REMOTE_TYPES = frozenset({"url", "github", "data_resources", "flow"})


class ReservedRemoteTypeError(ValueError):
    """Raised when a plugin tries to register a builtin ``remote.type``."""


class UnknownRemoteTypeError(ValueError):
    """Raised when ``get_remote_type`` is asked for an unregistered name."""


@dataclass(frozen=True)
class RemoteType:
    """Registered materialiser for one ``remote.type``."""

    name: str
    materialise: Callable


_REGISTRY: dict[str, RemoteType] = {}


def is_reserved_remote_type(name: str) -> bool:
    """Return True if *name* is a lynguine builtin ``remote.type``."""
    return name in RESERVED_REMOTE_TYPES


def register_remote_type(name: str, *, materialise) -> RemoteType:
    """Register a file-producing remote materialiser.

    Replaces any prior plugin entry with the same *name*. Builtin names
    in ``RESERVED_REMOTE_TYPES`` cannot be registered.
    """
    if not isinstance(name, str) or not name.strip():
        raise ValueError("remote type name must be a non-empty string")
    name = name.strip()
    if name in RESERVED_REMOTE_TYPES:
        raise ReservedRemoteTypeError(
            f"Cannot register reserved remote type {name!r}"
        )
    if not callable(materialise):
        raise ValueError(
            f"remote type {name!r} materialise must be callable"
        )
    spec = RemoteType(name=name, materialise=materialise)
    _REGISTRY[name] = spec
    return spec


def get_remote_type(name: str) -> RemoteType:
    """Return the registered plugin remote, or raise ``UnknownRemoteTypeError``."""
    spec = resolve_registered_remote_type(name)
    if spec is None:
        known = list_remote_types()
        extra = (
            f" Registered plugin remotes: {', '.join(known)}."
            if known
            else " No plugin remotes are registered."
        )
        raise UnknownRemoteTypeError(
            f'Unknown remote type "{name}".{extra}'
        )
    return spec


def list_remote_types() -> list[str]:
    """Return registered plugin remote names, sorted."""
    return sorted(_REGISTRY)


def list_known_remote_types() -> list[str]:
    """Return builtin plus registered remote names, sorted."""
    return sorted(RESERVED_REMOTE_TYPES | set(_REGISTRY))


def unknown_remote_type_message(rtype: str) -> str:
    """Error text for an unknown ``remote.type``."""
    known = list_known_remote_types()
    registered = list_remote_types()
    extra = ""
    if registered:
        extra = f" Registered plugin remotes: {', '.join(registered)}."
    return (
        f'Unknown remote.type "{rtype}". '
        f"Supported: {', '.join(known)}.{extra}"
    )


def _iter_entry_points():
    try:
        from importlib.metadata import entry_points
    except ImportError:  # pragma: no cover
        return []
    eps = entry_points()
    if hasattr(eps, "select"):
        return list(eps.select(group=ENTRY_POINT_GROUP))
    return list(eps.get(ENTRY_POINT_GROUP, []))  # type: ignore[arg-type]


def _load_entry_point(name: str) -> bool:
    for ep in _iter_entry_points():
        if ep.name != name:
            continue
        dist = getattr(ep, "dist", None)
        dist_name = getattr(dist, "name", None) or getattr(ep, "value", name)
        log.info("Loading remote type %r from entry point %s", name, dist_name)
        loaded = ep.load()
        if name not in _REGISTRY and callable(loaded):
            loaded()
        if name not in _REGISTRY:
            value = getattr(ep, "value", None)
            raise ValueError(
                f"Entry point {value!r} for remote type {name!r} did not "
                f"call register_remote_type({name!r})"
            )
        return True
    return False


def resolve_registered_remote_type(name: str) -> RemoteType | None:
    """Return a plugin spec for *name*, loading a matching entry point if needed."""
    if name in RESERVED_REMOTE_TYPES:
        return None
    if name in _REGISTRY:
        return _REGISTRY[name]
    if _load_entry_point(name):
        return _REGISTRY.get(name)
    return None


def try_materialise_registered_remote(
    item, remote, interface=None, prompt=None
):
    """Materialise via a plugin if ``remote.type`` is registered.

    Returns ``(True, path)`` when handled, ``(False, None)`` when the type
    is not a plugin remote.
    """
    rtype = remote.get("type") if isinstance(remote, dict) else None
    if not isinstance(rtype, str) or not rtype.strip():
        return False, None
    spec = resolve_registered_remote_type(rtype.strip())
    if spec is None:
        return False, None
    return True, spec.materialise(
        item, remote, interface=interface, prompt=prompt
    )

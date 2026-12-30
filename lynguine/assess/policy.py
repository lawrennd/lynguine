"""Compute policies: which functions a flow uses (CIP-0044).

Nothing here checks a policy yet. ``functions_used`` lists the functions to check.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

PHASES = ("precompute", "compute", "postcompute")


@dataclass(frozen=True)
class FunctionUse:
    """One place where a flow names a compute function.

    ``where`` is the path to the name in the configuration, for example
    ``input.specifications[1].compute[0].function``.
    """

    function: str
    where: str


def functions_used(interface: Any) -> list[FunctionUse]:
    """List each compute function that a flow names, and where.

    It covers the top-level compute phases, the ``compute`` of each store and of any
    store nested in it, and the functions in ``function_args`` and ``view_args``. It
    reads the configuration only: no data is loaded, and nothing is changed.

    Entries from an inherited interface are included. Their ``where`` is the path in
    the combined configuration, because an inherited ``input`` is merged with the
    child's.

    A name is returned as written, even if it is a template that is filled in later.
    Some things are not covered:

    - keys that belong to an application, such as referia's ``review``; and
    - computes passed to the engine from Python.

    :param interface: The flow, as an ``Interface`` or a plain mapping.
    :return: One item for each place, so a function used twice appears twice.
    """
    found: list[FunctionUse] = []
    for phase in PHASES:
        if phase in interface:
            found.extend(_entry_uses(interface[phase], phase))
    for key in interface:
        if key in PHASES:
            continue
        value = interface[key]
        if _is_store(key, value):
            found.extend(_store_uses(value, str(key)))
    return found


def _is_store(key: Any, value: Any) -> bool:
    """Whether a top-level key is a store that loading, or ``store_args``, can read."""
    # Imported here because the engine will use this module.
    from .compute import _is_store_spec
    from .data import CustomDataFrame

    return key in CustomDataFrame.valid_data_types() or _is_store_spec(value)


def _mappings(value: Any, where: str) -> Iterator[tuple[Mapping, str]]:
    """Yield each mapping in ``value``, which may be one mapping or a list."""
    if isinstance(value, Mapping):
        yield value, where
    elif isinstance(value, list):
        for position, item in enumerate(value):
            if isinstance(item, Mapping):
                yield item, f"{where}[{position}]"


def _store_uses(store: Any, where: str) -> Iterator[FunctionUse]:
    for spec, path in _mappings(store, where):
        yield from _entry_uses(spec.get("compute"), f"{path}.compute")
        yield from _store_uses(spec.get("specifications"), f"{path}.specifications")


def _entry_uses(entries: Any, where: str) -> Iterator[FunctionUse]:
    for entry, path in _mappings(entries, where):
        if entry.get("function"):
            yield FunctionUse(str(entry["function"]), f"{path}.function")
        function_args = entry.get("function_args")
        if isinstance(function_args, Mapping):
            for name, function in function_args.items():
                if function:
                    yield FunctionUse(str(function), f"{path}.function_args.{name}")
        view_args = entry.get("view_args")
        if isinstance(view_args, Mapping):
            for name, view in view_args.items():
                yield from _view_uses(view, f"{path}.view_args.{name}")


def _view_uses(view: Any, where: str) -> Iterator[FunctionUse]:
    """Functions named by a view, or by any view inside it.

    ``{compute: {compute: [...]}}`` runs its functions. ``{compute: {function: ...}}``
    does not run at present, but is listed because it names one.
    """
    if isinstance(view, list):
        for position, item in enumerate(view):
            yield from _view_uses(item, f"{where}[{position}]")
    elif isinstance(view, Mapping):
        for key, value in view.items():
            path = f"{where}.{key}"
            if key == "local":
                continue  # Values for templates, not views.
            if key != "compute":
                yield from _view_uses(value, path)
                continue
            yield from _entry_uses(value, path)
            for spec, spec_path in _mappings(value, path):
                for phase in PHASES:
                    yield from _entry_uses(spec.get(phase), f"{spec_path}.{phase}")

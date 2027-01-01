"""Find where a flow uses the constant ``run_date`` (CIP-0044)."""

import re
from collections.abc import Mapping
from typing import Any

from ..util.dates import RUN_DATE
from ..util.liquid import liquid_root_identifiers

PHASES = ("precompute", "compute", "postcompute")

_WORD = re.compile(rf"\b{RUN_DATE}\b")
_DISPLAY = re.compile(rf"(?<!\{{)\{{{RUN_DATE}[}}.\[!:]")
_COLUMN_ARGS = frozenset({"row_args", "column_args", "subseries_args"})


def in_liquid(text: Any) -> bool:
    """Whether ``text`` is a Liquid template that uses the run date."""
    if not isinstance(text, str) or not _WORD.search(text):
        return False
    if "{{" not in text and "{%" not in text:
        return False
    try:
        return RUN_DATE in liquid_root_identifiers(text)
    except Exception:  # Not valid Liquid. Assume that the name is meant.
        return True


def used_by_store(store: Any) -> bool:
    """Whether Liquid that is filled in before a store is read uses the run date."""
    from .base import _LIQUID_SKIP_KEYS

    if isinstance(store, Mapping):
        return any(
            used_by_store(value)
            for key, value in store.items()
            if key not in _LIQUID_SKIP_KEYS
        )
    if isinstance(store, list):
        return any(used_by_store(value) for value in store)
    return isinstance(store, str) and "{{" in store and in_liquid(store)


def used_by_compute(entry: Any, *, view: bool = False) -> bool:
    """Whether compute entries, or an application's settings, read it as a column."""
    if isinstance(entry, list):
        return any(used_by_compute(item, view=view) for item in entry)
    if isinstance(entry, str):
        return in_liquid(entry) or bool(_DISPLAY.search(entry))
    if not isinstance(entry, Mapping):
        return False
    # A function gets these as they are, so the names in them are its own. Without a
    # function, ``args`` is an application's, and can hold a whole compute.
    not_expanded = {"template", "args"} if "function" in entry else {"template"}
    for key, value in entry.items():
        if key in _COLUMN_ARGS and isinstance(value, Mapping):
            if RUN_DATE in value.values():
                return True
        elif key == "field" and view:
            if value == RUN_DATE:
                return True
        elif key == "view_args":
            if isinstance(value, Mapping) and any(
                used_by_compute(item, view=True) for item in value.values()
            ):
                return True
        elif key not in not_expanded and used_by_compute(value, view=view):
            return True
    return False

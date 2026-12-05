"""Safe YAML loading that prefers the libyaml-backed loader (CIP-001D).

``yaml.safe_load`` uses the pure-Python ``SafeLoader``, which is roughly
ten times slower than ``CSafeLoader`` on large stores. ``safe_load`` here
parses the same safe YAML subset, uses ``CSafeLoader`` when libyaml is
available, and otherwise falls back to ``SafeLoader``. This module imports
nothing from the rest of lynguine so any reader can use it.
"""

from __future__ import annotations

from typing import Any

import yaml


def resolve_safe_loader() -> type:
    """Return ``CSafeLoader`` if PyYAML was built with libyaml, else ``SafeLoader``."""
    loader = getattr(yaml, "CSafeLoader", None)
    return loader if loader is not None else yaml.SafeLoader


SAFE_LOADER: type = resolve_safe_loader()


def safe_load(stream: Any, loader: type | None = None) -> Any:
    """Parse ``stream`` as safe YAML, as ``yaml.safe_load`` does, but faster.

    :param stream: A string, bytes, or open file object.
    :param loader: Override the loader class (tests use this to exercise the
        pure-Python fallback). Defaults to :data:`SAFE_LOADER`.
    """
    return yaml.load(stream, Loader=loader or SAFE_LOADER)

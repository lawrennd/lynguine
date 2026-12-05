"""Explicit compute-engine selection (CIP-0007 Phase 3).

Selection is by injection (``compute`` / ``compute_cls``) or by an interface
``compute_profile`` key. There is **no** silent ``try: import vongole``
fallback: profiles that need vongole raise an actionable import error naming
``lynguine[assess]``.
"""

from __future__ import annotations

from typing import Any, Mapping, Optional, Type

from .compute import Compute

# Canonical profile ids (see cip/cip0007/restricted-referia.md).
PROFILE_ACCESS = "access"
PROFILE_RESTRICTED = "restricted"
PROFILE_UNRESTRICTED = "unrestricted"

# Profiles that require the vongole package (lynguine[assess]).
_VONGOLE_PROFILES = frozenset({PROFILE_RESTRICTED, PROFILE_UNRESTRICTED})

# Default when the interface omits compute_profile: lynguine access engine only.
_DEFAULT_PROFILE = PROFILE_ACCESS

VALID_PROFILES = frozenset(
    {PROFILE_ACCESS, PROFILE_RESTRICTED, PROFILE_UNRESTRICTED}
)

_ASSESS_EXTRA_HINT = (
    "Install vongole "
    '(pip install "vongole @ git+https://github.com/lawrennd/vongole.git"; '
    "or pip install 'lynguine[assess]' once vongole is on PyPI)."
)


def profile_from_interface(
    interface: Any,
    compute_profile: Optional[str] = None,
) -> str:
    """Return the compute profile id for *interface*.

    Explicit ``compute_profile`` wins; otherwise read
    ``interface["compute_profile"]``; otherwise ``access``.
    """
    if compute_profile is not None and str(compute_profile).strip() != "":
        return str(compute_profile).strip()
    if interface is None:
        return _DEFAULT_PROFILE
    try:
        if isinstance(interface, Mapping) and "compute_profile" in interface:
            value = interface["compute_profile"]
            if value is not None and str(value).strip() != "":
                return str(value).strip()
        elif hasattr(interface, "__contains__") and "compute_profile" in interface:
            value = interface["compute_profile"]
            if value is not None and str(value).strip() != "":
                return str(value).strip()
    except (TypeError, KeyError):
        pass
    return _DEFAULT_PROFILE


def require_vongole_compute(profile: str) -> Type[Compute]:
    """Import ``vongole.assess.compute.Compute`` or raise a clear error."""
    try:
        from vongole.assess.compute import Compute as VongoleCompute
    except ImportError as exc:
        raise ImportError(
            f"compute_profile={profile!r} requires the vongole package. "
            f"{_ASSESS_EXTRA_HINT}"
        ) from exc
    return VongoleCompute


def resolve_compute_cls(
    interface: Any = None,
    *,
    compute_cls: Optional[Type[Compute]] = None,
    compute_profile: Optional[str] = None,
) -> Type[Compute]:
    """Resolve which Compute class to construct.

    :param interface: Flow / interface mapping (may carry ``compute_profile``).
    :param compute_cls: Explicit class wins over profile selection.
    :param compute_profile: Override profile id (else read from interface).
    :returns: A ``Compute`` subclass (lynguine base or vongole).
    :raises ValueError: Unknown profile id.
    :raises ImportError: Profile needs vongole but it is not installed.
    """
    if compute_cls is not None:
        return compute_cls

    profile = profile_from_interface(interface, compute_profile)
    if profile not in VALID_PROFILES:
        raise ValueError(
            f"Unknown compute_profile {profile!r}; "
            f"expected one of {sorted(VALID_PROFILES)}"
        )

    if profile in _VONGOLE_PROFILES:
        return require_vongole_compute(profile)

    return Compute


def missing_component_hint(function: str, *, extra: Optional[str] = None) -> str:
    """Actionable suffix for unknown / not-installed compute names."""
    parts = [
        f"Function {function!r} is not registered on the selected compute engine."
    ]
    if extra:
        parts.append(f"It may require optional extra {extra!r}.")
    parts.append(
        "Use compute_profile 'restricted' or 'unrestricted' with "
        f"{_ASSESS_EXTRA_HINT} Or inject compute=/compute_cls= explicitly."
    )
    return " ".join(parts)

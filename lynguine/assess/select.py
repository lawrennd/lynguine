"""Explicit compute-engine selection (CIP-0007 Phase 3 / CIP-0021).

Selection is by injection (``compute`` / ``compute_cls``) or by an interface
``compute_profile`` key. CIP-0021 composes the vongole registry onto
``lynguine.assess.compute.Compute`` for ``restricted`` / ``unrestricted``;
``vongole.Compute`` remains an optional shim for referia until Phase 3.
"""

from __future__ import annotations

from typing import Any, Mapping, Optional, Type

from .compute import Compute

# Canonical profile ids (see cip/cip0007/restricted-referia.md and CIP-0025).
PROFILE_ACCESS = "access"
PROFILE_RESTRICTED = "restricted"
PROFILE_UNRESTRICTED = "unrestricted"
PROFILE_DEVELOPMENT = "development"

# Profiles that compose vongole admissions onto the lynguine engine (CIP-0021 / CIP-0025).
_REGISTRY_PROFILES = frozenset(
    {PROFILE_RESTRICTED, PROFILE_UNRESTRICTED, PROFILE_DEVELOPMENT}
)

# Default when the interface omits compute_profile: lynguine access engine only.
_DEFAULT_PROFILE = PROFILE_ACCESS

VALID_PROFILES = frozenset(
    {
        PROFILE_ACCESS,
        PROFILE_RESTRICTED,
        PROFILE_UNRESTRICTED,
        PROFILE_DEVELOPMENT,
    }
)

_ASSESS_HINT = (
    "Use compute_profile 'restricted' or 'unrestricted' to compose "
    "vongole-admitted names (vongole is a lynguine core dependency as of "
    "CIP-0021). Or inject compute=/compute_cls= explicitly."
)

# Back-compat alias for older error strings / tests.
_ASSESS_EXTRA_HINT = (
    "Install assessment compute via pip install 'lynguine[assess]' "
    "(or pip install vongole). " + _ASSESS_HINT
)


def _interface_contains(interface: Any, key: str) -> bool:
    if interface is None:
        return False
    try:
        if isinstance(interface, Mapping):
            return key in interface
        if hasattr(interface, "__contains__"):
            return key in interface
    except (TypeError, KeyError):
        return False
    return False


def profile_from_interface(
    interface: Any,
    compute_profile: Optional[str] = None,
) -> str:
    """Return the compute profile id for *interface*.

    Explicit ``compute_profile`` wins; otherwise read
    ``interface["compute_profile"]``; otherwise ``access``.
    Refuses ``candidate_paths`` and unapproved ``compute_profile='development'``
    inside ``interface`` so a page cannot escalate its own trust (CIP-0025).
    """
    if _interface_contains(interface, "candidate_paths"):
        raise ValueError(
            "candidate_paths cannot be set in interface configuration; "
            "pass operator candidate_paths=... at engine/server start"
        )
    explicit = (
        str(compute_profile).strip()
        if compute_profile is not None and str(compute_profile).strip() != ""
        else None
    )
    iface_profile: Optional[str] = None
    if _interface_contains(interface, "compute_profile"):
        value = interface["compute_profile"]
        if value is not None and str(value).strip() != "":
            iface_profile = str(value).strip()
    if explicit is None and iface_profile == PROFILE_DEVELOPMENT:
        raise ValueError(
            "compute_profile='development' cannot be enabled from page/interface "
            "configuration; select it explicitly via operator flags or harness"
        )
    if explicit is not None:
        return explicit
    if iface_profile is not None:
        return iface_profile
    return _DEFAULT_PROFILE


def require_vongole_compute(profile: str) -> Type[Compute]:
    """Import ``vongole.assess.compute.Compute`` shim (optional referia path).

    CIP-0021 selection no longer requires this class; prefer composing the
    registry on :class:`lynguine.assess.compute.Compute`. Kept for explicit
    ``compute_cls=`` / legacy callers.
    """
    try:
        from vongole.assess.compute import Compute as VongoleCompute
    except ImportError as exc:
        raise ImportError(
            f"vongole.Compute shim unavailable for profile={profile!r}. "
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

    CIP-0021: all profiles use :class:`lynguine.assess.compute.Compute`; the
    profile is applied in ``Compute.__init__`` / ``from_flow`` via the
    interface. Explicit ``compute_cls`` still wins (e.g. vongole shim).

    :param interface: Flow / interface mapping (may carry ``compute_profile``).
    :param compute_cls: Explicit class wins over profile selection.
    :param compute_profile: Override profile id (else read from interface).
    :returns: A ``Compute`` class (lynguine base unless overridden).
    :raises ValueError: Unknown profile id.
    """
    if compute_cls is not None:
        return compute_cls

    profile = profile_from_interface(interface, compute_profile)
    if profile not in VALID_PROFILES:
        raise ValueError(
            f"Unknown compute_profile {profile!r}; "
            f"expected one of {sorted(VALID_PROFILES)}"
        )

    # Registry composition happens inside lynguine.Compute (CIP-0021).
    _ = profile  # validated above; class is always lynguine Compute
    return Compute


def missing_component_hint(function: str, *, extra: Optional[str] = None) -> str:
    """Actionable suffix for unknown / not-installed compute names."""
    parts = [
        f"Function {function!r} is not registered on the selected compute engine."
    ]
    if extra:
        parts.append(f"It may require optional extra {extra!r}.")
    parts.append(_ASSESS_HINT)
    return " ".join(parts)

"""CIP-0007 Phase 3: explicit compute_profile selection (no silent vongole)."""

from __future__ import annotations

import importlib.util

import pytest

from lynguine.assess.compute import Compute
from lynguine.assess.data import CustomDataFrame
from lynguine.assess import select


def test_default_profile_is_access():
    assert select.profile_from_interface({}) == select.PROFILE_ACCESS
    assert select.profile_from_interface(None) == select.PROFILE_ACCESS


def test_profile_from_interface_reads_key():
    assert (
        select.profile_from_interface({"compute_profile": "restricted"})
        == select.PROFILE_RESTRICTED
    )


def test_resolve_default_is_lynguine_compute():
    assert select.resolve_compute_cls({}) is Compute
    assert select.resolve_compute_cls({"compute_profile": "access"}) is Compute


def test_resolve_explicit_compute_cls_wins():
    class Dummy(Compute):
        pass

    assert (
        select.resolve_compute_cls(
            {"compute_profile": "restricted"},
            compute_cls=Dummy,
        )
        is Dummy
    )


def test_unknown_profile_raises():
    with pytest.raises(ValueError, match="Unknown compute_profile"):
        select.resolve_compute_cls({"compute_profile": "science"})


def test_restricted_without_vongole_names_assess_extra(monkeypatch):
    monkeypatch.setattr(
        select,
        "require_vongole_compute",
        lambda profile: (_ for _ in ()).throw(
            ImportError(
                f"compute_profile={profile!r} requires the vongole package. "
                f"{select._ASSESS_EXTRA_HINT}"
            )
        ),
    )

    with pytest.raises(ImportError, match=r"lynguine\[assess\]"):
        select.resolve_compute_cls({"compute_profile": "restricted"})


def test_compute_from_flow_default_stays_lynguine():
    engine = CustomDataFrame.compute_from_flow({})
    assert type(engine) is Compute


def test_compute_from_flow_restricted_without_vongole(monkeypatch):
    monkeypatch.setattr(
        select,
        "require_vongole_compute",
        lambda profile: (_ for _ in ()).throw(
            ImportError(
                f"compute_profile={profile!r} requires the vongole package. "
                f"{select._ASSESS_EXTRA_HINT}"
            )
        ),
    )
    with pytest.raises(ImportError, match=r"lynguine\[assess\]"):
        CustomDataFrame.compute_from_flow({"compute_profile": "restricted"})


def test_missing_component_hint_mentions_assess():
    msg = select.missing_component_hint("llm_summarise", extra="vongole[llm]")
    assert "llm_summarise" in msg
    assert "vongole[llm]" in msg
    assert "lynguine[assess]" in msg


def test_unknown_function_error_is_actionable():
    engine = Compute({})
    with pytest.raises(ValueError, match=r"lynguine\[assess\]"):
        engine.gcf_("definitely_not_a_registered_function", data=None)


@pytest.mark.skipif(
    importlib.util.find_spec("vongole") is None,
    reason="vongole not installed (access-only env)",
)
def test_restricted_with_vongole_selects_vongole_compute():
    from vongole.assess.compute import Compute as VongoleCompute

    cls = select.resolve_compute_cls({"compute_profile": "restricted"})
    assert cls is VongoleCompute
    engine = CustomDataFrame.compute_from_flow({"compute_profile": "restricted"})
    assert isinstance(engine, VongoleCompute)
    assert engine.compute_profile == "restricted"

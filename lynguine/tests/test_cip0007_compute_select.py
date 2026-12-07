"""CIP-0007 / CIP-0021: explicit compute_profile selection + composition."""

from __future__ import annotations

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


def test_resolve_all_profiles_use_lynguine_compute():
    assert select.resolve_compute_cls({}) is Compute
    assert select.resolve_compute_cls({"compute_profile": "access"}) is Compute
    assert select.resolve_compute_cls({"compute_profile": "restricted"}) is Compute
    assert select.resolve_compute_cls({"compute_profile": "unrestricted"}) is Compute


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


def test_compute_from_flow_default_stays_lynguine_access():
    engine = CustomDataFrame.compute_from_flow({})
    assert type(engine) is Compute
    assert engine.compute_profile == select.PROFILE_ACCESS


def test_compute_from_flow_restricted_composes_on_lynguine():
    engine = CustomDataFrame.compute_from_flow({"compute_profile": "restricted"})
    assert type(engine) is Compute
    assert engine.compute_profile == select.PROFILE_RESTRICTED


def test_compute_from_flow_kwarg_profile_override():
    engine = CustomDataFrame.compute_from_flow(
        {},
        compute_profile="restricted",
    )
    assert engine.compute_profile == select.PROFILE_RESTRICTED


def test_missing_component_hint_mentions_profiles():
    msg = select.missing_component_hint("llm_summarise", extra="vongole[llm]")
    assert "llm_summarise" in msg
    assert "vongole[llm]" in msg
    assert "restricted" in msg or "unrestricted" in msg


def test_unknown_function_on_access_is_actionable():
    engine = Compute({})
    with pytest.raises(ValueError, match="restricted|unrestricted|not registered"):
        engine.gcf_("definitely_not_a_registered_function", data=None)


def test_unknown_function_on_restricted_annotates_profile():
    engine = Compute({"compute_profile": "restricted"})
    with pytest.raises(ValueError, match="compute_profile='restricted'"):
        engine.gcf_("definitely_not_a_registered_function", data=None)

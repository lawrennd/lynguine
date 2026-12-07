"""CIP-0021 Phase 2: compose vongole-admitted names onto lynguine.Compute."""

from __future__ import annotations

import pytest

from lynguine.assess.compute import Compute
from lynguine.assess.data import CustomDataFrame

pytest.importorskip("vongole")


def test_access_profile_excludes_admitted_seeds():
    from vongole.seeds import load_seeds

    load_seeds()
    engine = Compute({})
    names = {entry["name"] for entry in engine._compute_functions_list()}
    assert "today" in names
    # Seed arithmetic lives in vongole; access profile must not compose it.
    assert "add" not in names


def test_restricted_profile_includes_admitted_seeds():
    engine = Compute({"compute_profile": "restricted"})
    names = {entry["name"] for entry in engine._compute_functions_list()}
    assert "today" in names
    assert "add" in names
    assert "word_count" in names


def test_restricted_from_flow_kwarg_composes_seeds():
    engine = CustomDataFrame.compute_from_flow({}, compute_profile="restricted")
    names = {entry["name"] for entry in engine._compute_functions_list()}
    assert "add" in names


def test_resolve_arg_types_from_vongole_spec():
    engine = Compute({"compute_profile": "restricted"})
    types = engine.resolve_arg_types("add")
    assert types is not None
    assert "a" in types and "b" in types


def test_access_resolve_arg_types_is_none():
    engine = Compute({})
    assert engine.resolve_arg_types("add") is None

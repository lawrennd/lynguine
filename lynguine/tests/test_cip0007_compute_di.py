"""CIP-0007 Phase 1: compute engine dependency injection."""

from __future__ import annotations

import pandas as pd
import pytest

from lynguine.access.io import finalize_data
from lynguine.assess.compute import Compute
from lynguine.assess.data import CustomDataFrame


class _RecordingCompute(Compute):
    """Subclass used to prove compute_cls / injection selection."""

    constructed_from: list = []

    def __init__(self, *args, **kwargs):
        type(self).constructed_from.append(self)
        super().__init__(*args, **kwargs)


@pytest.fixture(autouse=True)
def _clear_recording():
    _RecordingCompute.constructed_from = []
    yield
    _RecordingCompute.constructed_from = []


def test_compute_from_flow_default_is_lynguine_compute():
    engine = CustomDataFrame.compute_from_flow({})
    assert type(engine) is Compute


def test_compute_from_flow_compute_cls_builds_subclass():
    engine = CustomDataFrame.compute_from_flow({}, compute_cls=_RecordingCompute)
    assert isinstance(engine, _RecordingCompute)
    assert len(_RecordingCompute.constructed_from) == 1


def test_compute_from_flow_accepts_injected_instance():
    injected = _RecordingCompute({})
    _RecordingCompute.constructed_from.clear()
    engine = CustomDataFrame.compute_from_flow({}, compute=injected)
    assert engine is injected
    assert _RecordingCompute.constructed_from == []


def test_extract_compute_returns_engine_not_computes_list():
    cdf = CustomDataFrame({})
    engine = cdf._extract_compute({"compute": []})
    assert isinstance(engine, Compute)
    assert not isinstance(engine, list)


def test_custom_dataframe_dict_compute_config_yields_engine():
    cdf = CustomDataFrame({}, compute={"compute": []})
    assert isinstance(cdf.compute, Compute)


def test_finalize_data_uses_injected_compute(monkeypatch):
    calls = {"prep": 0}

    class Injected(Compute):
        def prep(self, compute, df):
            calls["prep"] += 1
            return super().prep(compute, df)

    def double_a(a=None, **kwargs):
        return int(a) * 2

    df = pd.DataFrame({"a": [2, 3], "b": [None, None]})
    interface = {
        "compute": [
            {
                "function": "double_a",
                "field": "b",
                "row_args": {"a": "a"},
            }
        ]
    }

    engine = Injected({})
    monkeypatch.setattr(Injected, "load_liquid", lambda self, interface: None)
    monkeypatch.setattr(Injected, "add_liquid_filters", lambda self: None)
    monkeypatch.setattr(
        Injected,
        "_compute_functions_list",
        lambda self: [
            {"name": "double_a", "function": double_a, "default_args": {}}
        ],
    )
    # Rebuild after monkeypatch so registry sees the stubbed list.
    engine = Injected(interface)

    out, _ = finalize_data(df.copy(), interface, compute=engine)
    assert list(out["b"]) == [4, 6]
    assert calls["prep"] >= 1


def test_finalize_data_lazy_default_without_injection(monkeypatch):
    def double_a(a=None, **kwargs):
        return int(a) * 2

    df = pd.DataFrame({"a": [1], "b": [None]})
    monkeypatch.setattr(Compute, "load_liquid", lambda self, interface: None)
    monkeypatch.setattr(Compute, "add_liquid_filters", lambda self: None)
    monkeypatch.setattr(
        Compute,
        "_compute_functions_list",
        lambda self: [
            {"name": "double_a", "function": double_a, "default_args": {}}
        ],
    )
    out, _ = finalize_data(
        df.copy(),
        {
            "compute": [
                {
                    "function": "double_a",
                    "field": "b",
                    "row_args": {"a": "a"},
                }
            ]
        },
    )
    assert list(out["b"]) == [2]

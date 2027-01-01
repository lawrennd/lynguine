"""Issue #145: hot-path column membership checks avoid rebuilding CustomDataFrame.columns."""

from __future__ import annotations

import pandas as pd
import pytest

from lynguine.assess.compute import Compute
from lynguine.assess.data import CustomDataFrame


def test_has_column_across_store_types_and_mutations():
    df = pd.DataFrame(
        {
            "x": [1, 2],
            "p": ["same", "same"],
            "out": [None, None],
        }
    )
    cdf = CustomDataFrame(
        df,
        colspecs={"input": ["x"], "parameters": ["p"], "output": ["out"]},
    )

    assert cdf.has_column("x") is True
    assert cdf.has_column("p") is True
    assert cdf.has_column("out") is True
    assert cdf.has_column("missing") is False

    cdf.add_column("extra", [10, 20], colspec="cache")
    assert cdf.has_column("extra") is True

    cdf.drop_column("extra")
    assert cdf.has_column("extra") is False


def test_has_column_does_not_treat_autocache_missing_as_present():
    cdf = CustomDataFrame(pd.DataFrame({"x": [1, 2]}), colspecs={"input": ["x"]})
    assert cdf.autocache is True
    assert cdf.has_column("nonexistent") is False
    assert cdf.ismutable("nonexistent") is True


def test_run_all_and_cell_access_avoid_rebuilding_columns(monkeypatch):
    df = pd.DataFrame(
        {
            "a": ["h", "w"],
            "b": ["i", "o"],
            "c": ["!", "r"],
            "d": ["", "ld"],
            "out": [None, None],
        }
    )
    cdf = CustomDataFrame(
        df,
        colspecs={"input": ["a", "b", "c", "d"], "output": ["out"]},
    )
    compute = Compute(
        {
            "compute": [
                {
                    "function": "render_liquid",
                    "field": "out",
                    "refresh": True,
                    "args": {"template": "{{ a }}{{ b }}{{ c }}{{ d }}"},
                    "row_args": {"a": "a", "b": "b", "c": "c", "d": "d"},
                }
            ]
        }
    )

    calls = 0
    orig_columns = CustomDataFrame.columns.fget

    def counting_columns(self):
        nonlocal calls
        calls += 1
        return orig_columns(self)

    monkeypatch.setattr(CustomDataFrame, "columns", property(counting_columns))

    compute.run_all(cdf)

    assert calls == 0
    assert cdf.at[0, "out"] == "hi!"
    assert cdf.at[1, "out"] == "world"
    assert cdf.ismutable("out") is True
    assert cdf.ismutable("a") is False
    assert calls == 0


def test_has_column_fallback_for_plain_dataframe():
    from lynguine.assess.compute import _has_column

    df = pd.DataFrame({"x": [1, 2]})
    assert _has_column(df, "x") is True
    assert _has_column(df, "y") is False


def test_set_selector_uses_has_column(monkeypatch):
    df = pd.DataFrame({"grp": ["a", "b"], "val": [1, 2]}, index=[0, 0])
    cdf = CustomDataFrame(df, colspecs={"series": ["grp", "val"]})

    def forbid_columns(self):
        raise AssertionError("columns should not be built by set_selector")

    monkeypatch.setattr(CustomDataFrame, "columns", property(forbid_columns))

    cdf.set_selector("grp")
    assert cdf.get_selector() == "grp"
    with pytest.raises(KeyError):
        cdf.set_selector("missing")

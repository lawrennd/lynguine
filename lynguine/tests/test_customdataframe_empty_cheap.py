"""``CustomDataFrame.empty`` must not materialise the joined frame."""

import pandas as pd
import pytest

from lynguine.assess.data import CustomDataFrame


def _frame():
    df = pd.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})
    df.index.name = "idx"
    return CustomDataFrame(data=df, colspecs={"input": ["a", "b"]})


def test_empty_false_without_materialising(monkeypatch):
    cdf = _frame()

    def boom(self):
        raise AssertionError("to_pandas must not be called for a non-empty frame")

    monkeypatch.setattr(CustomDataFrame, "to_pandas", boom)
    assert cdf.empty is False


def test_empty_true_for_no_columns():
    assert CustomDataFrame(data=pd.DataFrame()).empty is True


def test_to_pandas_columns_restricts_output():
    cdf = _frame()
    out = cdf.to_pandas(columns=["a"])
    assert list(out.columns) == ["a"]
    assert list(cdf["a"]) == [1, 2, 3]

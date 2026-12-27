"""``from_dict`` and ``dot`` on a real ``CustomDataFrame``.

Backlog: 2026-12-27_from-dict-and-dot-always-fail.
"""

import pandas as pd
import pytest

from lynguine.assess.data import CustomDataFrame


@pytest.fixture
def left():
    return pd.DataFrame({"a": [1, 2], "b": [3, 4]}, index=["x", "y"])


@pytest.fixture
def right():
    return pd.DataFrame({"p": [5, 6], "q": [7, 8]}, index=["a", "b"])


def test_from_dict_matches_the_constructor():
    data = {"a": [1, 2], "b": ["u", "v"]}
    frame = CustomDataFrame.from_dict(data)
    expected = CustomDataFrame(pd.DataFrame(data))
    assert isinstance(frame, CustomDataFrame)
    pd.testing.assert_frame_equal(frame.to_pandas(), expected.to_pandas())
    assert frame.colspecs == expected.colspecs


def test_from_dict_passes_options_to_pandas():
    frame = CustomDataFrame.from_dict(
        {"x": [1, 2], "y": [3, 4]}, orient="index", columns=["a", "b"]
    )
    assert list(frame.columns) == ["a", "b"]
    assert list(frame.index) == ["x", "y"]


def test_dot_matches_pandas(left, right):
    result = CustomDataFrame(left).dot(CustomDataFrame(right))
    assert isinstance(result, CustomDataFrame)
    pd.testing.assert_frame_equal(result.to_pandas(), left.dot(right))


def test_matmul_accepts_a_pandas_frame(left, right):
    result = CustomDataFrame(left) @ right
    pd.testing.assert_frame_equal(result.to_pandas(), left @ right)

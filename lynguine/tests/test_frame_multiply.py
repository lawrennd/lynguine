"""``multiply`` and ``*`` on a real ``CustomDataFrame``.

Backlog: 2026-12-27_multiply-by-a-number-fails.
"""

import pandas as pd
import pytest

from lynguine.assess.data import CustomDataFrame


@pytest.fixture
def values():
    return pd.DataFrame({"a": [1, 2], "b": [3, 4]})


def test_multiply_by_a_number_matches_pandas(values):
    frame = CustomDataFrame(values)
    pd.testing.assert_frame_equal(frame.multiply(2).to_pandas(), values * 2)
    pd.testing.assert_frame_equal((frame * 2).to_pandas(), values * 2)


def test_multiply_by_a_frame_matches_pandas(values):
    frame = CustomDataFrame(values)
    pd.testing.assert_frame_equal(frame.multiply(frame).to_pandas(), values * values)

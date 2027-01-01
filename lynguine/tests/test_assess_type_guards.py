"""Clear errors for the cases that ty found in ``assess/`` (CIP-0042)."""

import pandas as pd
import pytest

from lynguine.assess.compute import Compute, ComputeOutcome
from lynguine.assess.data import CustomDataFrame


@pytest.fixture
def frame():
    return CustomDataFrame(pd.DataFrame({"a": [1, 2], "b": [3, 4]}, index=["x", "y"]))


@pytest.fixture
def repeated():
    data = pd.DataFrame({"when": ["C", "B", "B", "A"]}, index=["r"] * 4)
    return CustomDataFrame(
        data, colspecs={"series": ["when"]}, index="r", selector="when", subindex="B"
    )


@pytest.mark.parametrize("key", ["x", ("x", slice(None))])
def test_loc_says_that_a_whole_row_cannot_be_set(frame, key):
    with pytest.raises(TypeError, match="Name the columns"):
        frame.loc[key] = 9


def test_get_subseries_without_series_columns(frame):
    with pytest.raises(AttributeError, match="no series columns"):
        frame.get_subseries()


@pytest.mark.parametrize("which", ["previous", "next", "earlier", "later", "others"])
def test_tally_says_that_a_repeated_entry_is_ambiguous(repeated, which):
    with pytest.raises(ValueError, match="is repeated"):
        repeated.tally_series({"which": which})


@pytest.mark.parametrize(
    "which, expected", [("pop", ["C"]), ("bottom", ["A"]), ("all", ["C", "B", "B", "A"])]
)
def test_tally_options_that_allow_a_repeated_entry(repeated, which, expected):
    assert list(repeated.tally_series({"which": which})) == expected


def test_failed_outcome_without_an_error(frame):
    compute = Compute({})
    plan = compute.plan(frame, {"function": "today", "field": "a", "refresh": True})
    with pytest.raises(TypeError, match="needs an error"):
        compute.apply(frame, plan, ComputeOutcome(ok=False))

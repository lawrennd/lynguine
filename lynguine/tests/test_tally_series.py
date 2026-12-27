"""The tally ``which`` options, on a real ``CustomDataFrame`` series.

The option names assume the latest entry comes first, so ``previous`` is one further down.

Backlog: 2026-12-27_tally-which-options-fail.
"""

import pandas as pd
import pytest

from lynguine.assess.data import CustomDataFrame

LATEST, MIDDLE, EARLIEST = "2024", "2023", "2022"
ORDER = [LATEST, MIDDLE, EARLIEST]


@pytest.fixture
def frame():
    df = pd.DataFrame({"year": ORDER, "score": [30, 20, 10]}, index=["a", "a", "a"])
    cdf = CustomDataFrame(df, colspecs={"series": ["year", "score"]})
    cdf.set_index("a")
    cdf.set_selector("year")
    cdf.update_name_column_map("year", "year")
    cdf.update_name_column_map("score", "score")
    return cdf


@pytest.mark.parametrize(
    "which, at_latest, at_middle, at_earliest",
    [
        ("pop", [LATEST], [LATEST], [LATEST]),
        ("bottom", [EARLIEST], [EARLIEST], [EARLIEST]),
        # With nothing further in that direction, the current subindex is used.
        ("previous", [MIDDLE], [EARLIEST], [EARLIEST]),
        ("next", [LATEST], [LATEST], [MIDDLE]),
        ("earlier", [MIDDLE, EARLIEST], [EARLIEST], []),
        ("later", [], [LATEST], [LATEST, MIDDLE]),
        ("others", [MIDDLE, EARLIEST], [LATEST, EARLIEST], [LATEST, MIDDLE]),
        ("all", ORDER, ORDER, ORDER),
    ],
)
def test_which_selects_expected_subindices(frame, which, at_latest, at_middle, at_earliest):
    for current, expected in zip(ORDER, (at_latest, at_middle, at_earliest)):
        frame.set_subindex(current)
        assert list(frame.tally_series({"which": which})) == expected, current


@pytest.mark.parametrize("which", ["pop", "bottom", "previous", "next"])
def test_single_entry_series_uses_that_entry(which):
    df = pd.DataFrame({"year": [LATEST], "score": [30]}, index=["a"])
    cdf = CustomDataFrame(df, colspecs={"series": ["year", "score"]})
    cdf.set_index("a")
    cdf.set_selector("year")
    cdf.set_subindex(LATEST)
    assert list(cdf.tally_series({"which": which})) == [LATEST]


def test_tally_text_uses_the_selected_entry_and_restores_the_subindex(frame):
    frame.set_subindex(MIDDLE)
    text = frame.tally_to_value({"display": "{year}: {score}", "which": "previous"})
    assert text.strip() == "2022: 10"
    assert frame.get_subindex() == MIDDLE


def test_empty_tally_text_adds_no_blank_lines(frame):
    frame.set_subindex(MIDDLE)
    tally = {"begin": "", "display": "", "end": "", "which": "all"}
    assert frame.tally_to_value(tally) == ""

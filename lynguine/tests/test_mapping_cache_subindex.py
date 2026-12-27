"""The mapping cache must follow the focus within a series.

Backlog: 2026-12-27_mapping-cache-ignores-subindex.
"""

import pandas as pd
import pytest

from lynguine.assess.data import CustomDataFrame


@pytest.fixture
def frame():
    df = pd.DataFrame(
        {"year": ["2024", "2023"], "term": ["x", "y"], "score": [30, 20]},
        index=["a", "a"],
    )
    cdf = CustomDataFrame(df, colspecs={"series": ["year", "term", "score"]})
    cdf.set_index("a")
    cdf.set_selector("year")
    for name in ("year", "term", "score"):
        cdf.update_name_column_map(name, name)
    return cdf


def test_mapping_follows_the_subindex(frame):
    frame.set_subindex("2024")
    assert frame.mapping()["score"] == 30
    assert frame.mapping(names="score") == {"score": 30}
    frame.set_subindex("2023")
    assert frame.mapping()["score"] == 20
    assert frame.mapping(names="score") == {"score": 20}


def test_mapping_follows_the_selector():
    # The subindex "x" is also an index label, so changing selector does not reset it.
    df = pd.DataFrame({"p": ["x", "y"], "q": ["y", "x"], "s": [1, 2]}, index=["x", "x"])
    cdf = CustomDataFrame(df, colspecs={"series": ["p", "q", "s"]})
    cdf.set_index("x")
    cdf.set_selector("p")
    cdf.update_name_column_map("s", "s")
    cdf.set_subindex("x")
    assert cdf.mapping() == {"s": 1}
    cdf.set_selector("q")
    assert cdf.get_subindex() == "x"
    assert cdf.mapping() == {"s": 2}


def test_mapping_does_not_outlive_a_cleared_selector(frame):
    frame.set_subindex("2024")
    assert frame.mapping()["score"] == 30
    frame.set_selector(None)
    with pytest.raises(KeyError, match="Selector not set"):
        frame.mapping()


def test_tally_text_covers_every_entry(frame):
    text = frame.tally_to_value({"display": "{year}: {score}", "which": "all"})
    assert text.split() == ["2024:", "30", "2023:", "20"]

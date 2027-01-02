"""A singleton ``output`` (``select:``) survives changes to the frame, and is saved intact.

Backlog: 2027-01-01_singleton-output-lost-on-save.
"""

import pandas as pd
import pytest

from lynguine.assess.data import CustomDataFrame
from lynguine.config.interface import Interface

COLUMNS = ["a", "total", "note"]
STORED = {"total": 3, "note": "t"}


@pytest.fixture
def load(tmp_path):
    """Return a function that loads the flow from its files."""
    (tmp_path / "in.csv").write_text("id,a\ny,2\nx,1\n")
    (tmp_path / "out.csv").write_text("id,total,note\nonly,3,t\n")

    def _load():
        details = {"type": "csv", "directory": str(tmp_path), "index": "id"}
        return CustomDataFrame.from_flow(
            Interface(
                {
                    "input": {**details, "filename": "in.csv"},
                    "output": {**details, "filename": "out.csv", "select": "only"},
                },
                directory=str(tmp_path),
                user_file="flow.yml",
            )
        )

    return _load


@pytest.fixture
def saved(tmp_path):
    return lambda: (tmp_path / "out.csv").read_text()


CHANGES = {
    "sort_values": lambda frame: frame.sort_values("a", inplace=True),
    "sort_index": lambda frame: frame.sort_index(inplace=True),
    "filter columns": lambda frame: frame.filter(items=COLUMNS),
    "filter rows": lambda frame: frame.filter(items=["x"], axis=0),
    "filter to no rows": lambda frame: frame.filter(items=["absent"], axis=0),
    "update_from_pandas": lambda frame: frame.update_from_pandas(frame.to_pandas()),
}


@pytest.mark.parametrize("change", CHANGES.values(), ids=CHANGES.keys())
def test_change_keeps_the_singleton_and_its_file(load, saved, change):
    before = saved()
    frame = load()
    change(frame)
    assert isinstance(frame._d["output"], pd.Series)
    assert frame._d["output"].name == "only"
    assert frame._d["output"].to_dict() == STORED

    frame.save_flows()
    assert saved() == before
    assert load()._d["output"].to_dict() == STORED


def test_sorting_still_sorts_the_input(load):
    frame = load()
    frame.sort_values("a", inplace=True)
    assert list(frame.index) == ["x", "y"]
    assert frame.to_pandas()["total"].tolist() == [3, 3]


def test_update_changes_the_singleton_when_the_rows_agree(load, saved):
    frame = load()
    frame.update_from_pandas(frame.to_pandas().assign(total=9))
    frame.save_flows()
    assert saved() == "id,total,note\nonly,9,t\n"


def test_update_with_rows_that_differ_changes_nothing(load, saved):
    before = saved()
    frame = load()
    changed = frame.to_pandas().assign(a=[7, 8], total=[1, 2])
    with pytest.raises(ValueError, match="not all the same"):
        frame.update_from_pandas(changed, colspecs={"input": ["a"], "output": ["total"]})
    assert frame.colspecs == {"input": ["a"], "output": ["total", "note"]}
    assert frame.to_pandas()["a"].tolist() == [2, 1]
    frame.save_flows()
    assert saved() == before


def test_augment_adds_to_the_singleton(load, saved):
    frame = load()
    extra = pd.DataFrame({"z": [5, 5]}, index=["y", "x"])
    frame.augment_with_df(extra, {"output": ["z"]})
    assert frame._d["output"].name == "only"
    assert frame._d["output"].to_dict() == {**STORED, "z": 5}
    assert frame.to_pandas()["z"].tolist() == [5, 5]
    frame.save_flows()
    assert saved() == "id,total,note,z\nonly,3,t,5\n"


def test_augment_with_rows_that_differ_changes_nothing(load, saved):
    before = saved()
    frame = load()
    extra = pd.DataFrame({"b": [1, 2], "z": [5, 6]}, index=["y", "x"])
    with pytest.raises(ValueError, match="not all the same"):
        frame.augment_with_df(extra, {"cache": ["b"], "output": ["z"]})
    assert list(frame.columns) == COLUMNS
    frame.save_flows()
    assert saved() == before


def test_filter_to_no_rows_keeps_parameters():
    data = pd.DataFrame({"a": [1, 2], "p": [5, 5]}, index=["x", "y"])
    frame = CustomDataFrame(data, colspecs={"cache": ["a"], "parameters": ["p"]})
    frame.filter(items=["absent"], axis=0)
    assert frame._d["parameters"].to_dict() == {"p": 5}

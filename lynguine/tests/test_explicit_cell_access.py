"""Cells can be read and written by index without moving the focus (CIP-0040, step 1)."""

import pandas as pd
import pytest

from lynguine.assess.data import CustomDataFrame
from lynguine.util.dtypes import DeclaredTypeError


def _rows():
    """One column in each kind of store, for two records."""
    frame = CustomDataFrame(
        pd.DataFrame(
            {"read": [1, 2], "out": ["a", "b"], "note": ["c", "d"], "shared": ["p", "p"]},
            index=pd.Index(["r1", "r2"], name="key"),
        ),
        colspecs={"input": ["read"], "output": ["out"], "cache": ["note"], "parameters": ["shared"]},
    )
    frame.set_index("r1")
    frame.set_column("out")
    return frame


def _series(**colspecs):
    """Record r1 has entries a and b, and r2 has entry c."""
    frame = CustomDataFrame(
        pd.DataFrame({"day": ["a", "b", "c"], "score": [1, 2, 3]}, index=["r1", "r1", "r2"]),
        colspecs=colspecs or {"writeseries": ["day", "score"]},
    )
    frame.set_index("r1")
    frame.set_selector("day")
    frame.set_subindex("a")
    frame.set_column("score")
    return frame


def _focus(frame):
    return (frame._index, frame._column, frame._selector, frame._subindex)


ENTRY = {"selector": "day", "subindex": "b"}


@pytest.mark.parametrize("column", ["read", "out", "note", "shared", "key"])
def test_get_cell_agrees_with_the_focus(column):
    frame = _rows()
    before = _focus(frame)
    value = frame.get_cell("r2", column)
    assert _focus(frame) == before
    frame.set_index("r2")
    assert value == frame.get_value_column(column)


@pytest.mark.parametrize("column", ["out", "note", "shared"])
def test_set_cell_agrees_with_the_focus(column):
    explicit, focused = _rows(), _rows()
    before = _focus(explicit)
    explicit.set_cell("r2", column, 5)
    assert _focus(explicit) == before
    focused.set_index("r2")
    focused.set_value_column(5, column)
    pd.testing.assert_frame_equal(explicit.to_pandas(), focused.to_pandas())


def test_a_series_entry_is_read_and_written_without_moving_the_focus():
    frame = _series()
    before = _focus(frame)
    assert frame.get_cell("r1", "score", **ENTRY) == 2
    frame.set_cell("r1", "score", 9, **ENTRY)
    frame.set_cell("r2", "score", 8, selector="day", subindex="c")
    assert _focus(frame) == before
    assert frame._d["writeseries"]["score"].tolist() == [1, 9, 8]
    assert frame.get_cell("r2", "score", selector="day", subindex="c") == 8


@pytest.mark.parametrize("entry", [{}, {"selector": "day"}, {"subindex": "a"}])
def test_a_series_column_needs_a_selector_and_subindex(entry):
    frame = _series()
    with pytest.raises(ValueError, match='"score" is a series column'):
        frame.get_cell("r1", "score", **entry)
    with pytest.raises(ValueError, match='"score" is a series column'):
        frame.set_cell("r1", "score", 9, **entry)
    assert frame._d["writeseries"]["score"].tolist() == [1, 2, 3]


@pytest.mark.parametrize(
    "index, entry, message",
    [
        ("r1", {"selector": "day", "subindex": "c"}, 'Subindex "c" not found'),
        ("r2", {"selector": "day", "subindex": "a"}, 'Subindex "a" not found'),
        ("r1", {"selector": "absent", "subindex": "a"}, 'Selector "absent" not found'),
        ("r9", ENTRY, 'Index "r9" not found'),
    ],
)
def test_an_entry_that_is_not_there_is_an_error_and_adds_no_row(index, entry, message):
    frame = _series()
    with pytest.raises(KeyError, match=message):
        frame.get_cell(index, "score", **entry)
    with pytest.raises(KeyError, match=message):
        frame.set_cell(index, "score", 9, **entry)
    assert frame._d["writeseries"]["score"].tolist() == [1, 2, 3]


@pytest.mark.parametrize("index, column", [("r9", "out"), (None, "out"), ("r1", "absent")])
def test_a_cell_that_is_not_there_is_an_error_and_adds_nothing(index, column):
    frame = _rows()
    with pytest.raises(KeyError, match="not found"):
        frame.get_cell(index, column)
    with pytest.raises(KeyError, match="not found"):
        frame.set_cell(index, column, 5)
    pd.testing.assert_frame_equal(frame.to_pandas(), _rows().to_pandas())


def test_a_parameter_belongs_to_no_record():
    frame = _rows()
    frame.set_cell(None, "shared", "q")
    assert frame.get_cell(None, "shared") == "q"


def test_input_columns_and_the_index_cannot_be_written():
    frame = _rows()
    with pytest.raises(KeyError, match="immutable"):
        frame.set_cell("r1", "read", 5)
    with pytest.raises(KeyError, match="not found"):
        frame.set_cell("r1", "key", "r3")


def test_declared_types_apply():
    frame = _rows()
    frame.declared_dtypes = {"out": "str"}
    with pytest.raises(DeclaredTypeError):
        frame.set_cell("r2", "out", 5)
    frame.set_cell("r2", "out", None)
    assert frame.get_cell("r2", "out") is None


def test_a_write_is_seen_by_the_mapping():
    frame = _rows()
    frame.update_name_column_map(name="out", column="out")
    assert frame.mapping()["out"] == "a"
    frame.set_cell("r1", "out", "new")
    assert frame.mapping()["out"] == "new"


def test_the_focus_still_defaults_to_the_last_entry():
    frame = _series()
    frame.set_subindex(None)
    assert frame.get_value() == 2


def test_a_set_cell_that_calls_set_value_does_not_recurse():
    """referia defines ``set_cell`` this way, so ``set_value`` must not call it."""

    class Older(CustomDataFrame):
        def set_cell(self, index, column, value):
            self.set_index(index)
            self.set_column(column)
            self.set_value(value)

    frame = Older(pd.DataFrame({"out": ["a", "b"]}, index=["r1", "r2"]), colspecs={"output": ["out"]})
    frame.set_cell("r2", "out", "new")
    assert frame.get_cell("r2", "out") == "new"


def test_a_rule_in_write_cell_applies_to_both_forms():
    class Ruled(CustomDataFrame):
        def _write_cell(self, index, column, value, selector=None, subindex=None):
            super()._write_cell(index, column, f"<{value}>", selector, subindex)

        def set_index(self, index):
            raise AssertionError("the focus moved")

    frame = Ruled(pd.DataFrame({"out": ["a", "b"]}, index=["r1", "r2"]), colspecs={"output": ["out"]})
    frame.set_value(1)
    frame.set_cell("r2", "out", 2)
    assert frame.to_pandas()["out"].tolist() == ["<1>", "<2>"]


def test_a_repeated_entry_reads_and_writes_the_last():
    frame = CustomDataFrame(
        pd.DataFrame({"day": ["a", "a", "b"], "score": [1, 2, 3]}, index=["r1"] * 3),
        colspecs={"writeseries": ["day", "score"]},
    )
    entry = {"selector": "day", "subindex": "a"}
    assert frame.get_cell("r1", "score", **entry) == 2
    frame.set_cell("r1", "score", 9, **entry)
    assert frame._d["writeseries"]["score"].tolist() == [1, 9, 3]


def test_a_repeated_index_outside_a_series_is_an_error():
    frame = _rows()
    frame._d["output"] = pd.DataFrame({"out": ["a", "b"]}, index=["r1", "r1"])
    with pytest.raises(KeyError, match="not a series column"):
        frame.get_cell("r1", "out")


def test_set_value_still_adds_a_missing_series_entry():
    frame = _series()
    frame._subindex = "z"
    frame.set_value(7)
    assert frame.get_cell("r1", "score", selector="day", subindex="z") == 7


def test_a_constant_cannot_be_written():
    frame = CustomDataFrame(
        pd.DataFrame({"out": ["a"], "fixed": ["p"]}, index=["r1"]),
        colspecs={"output": ["out"], "constants": ["fixed"]},
    )
    assert frame.get_cell(None, "fixed") == "p"
    with pytest.raises(KeyError, match='"fixed" is immutable'):
        frame.set_cell("r1", "fixed", "q")

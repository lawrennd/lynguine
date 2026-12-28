"""Views, tallies and subseries by index, without moving the focus (CIP-0040, step 3)."""

import pandas as pd
import pytest

from lynguine.assess.compute import Compute
from lynguine.assess.data import CustomDataFrame


def _frame(cls=CustomDataFrame):
    """Record r1 has entries a, b and c. Record r2 has only c. The focus is r1, a."""
    frame = cls(
        pd.DataFrame(
            {
                "name": ["x", "x", "x", "y"],
                "day": ["a", "b", "c", "c"],
                "score": ["1", "2", "3", "4"],
            },
            index=pd.Index(["r1", "r1", "r1", "r2"], name="key"),
        ),
        colspecs={"output": ["name"], "writeseries": ["day", "score"]},
    )
    for column in ["name", "day", "score"]:
        frame.update_name_column_map(name=column, column=column)
    frame.compute = Compute({})
    frame.set_index("r1")
    frame.set_selector("day")
    frame.set_subindex("a")
    frame.set_column("name")
    return frame


def _focus(frame):
    return (frame._index, frame._column, frame._selector, frame._subindex)


def _refocus(index, subindex):
    frame = _frame()
    frame.set_index(index)
    frame.set_subindex(subindex)
    return frame


TALLY = {"display": "{day}{score}", "begin": "B", "end": "E"}
VIEWS = [
    {"field": "score"},
    {"display": "{key} {name} {day} {score}"},
    {"liquid": "{{name}} {{score}}"},
    {"liquid": "no names"},
    {"join": {"list": [{"field": "name"}, {"liquid": "{{day}}"}], "separator": "+"}},
    {"field": "name", "conditions": [{"equal": {"field": "day", "value": "c"}}]},
    {"field": "name", "conditions": [{"present": {"field": "score"}}]},
    {"field": "name", "conditions": [{"present": {"field": "absent"}}]},
    {"tally": TALLY},
    *({"tally": {**TALLY, "which": which}} for which in ["pop", "previous", "earlier", "later", "others"]),
]
ENTRIES = [("r1", "b"), ("r1", "c"), ("r2", "c")]
at_each_entry = pytest.mark.parametrize("index, subindex", ENTRIES)


@at_each_entry
@pytest.mark.parametrize("view", VIEWS, ids=str)
@pytest.mark.parametrize("method", ["view_to_value", "summary_view_to_value", "conditions"])
def test_a_view_by_index_agrees_with_the_focus(method, view, index, subindex):
    frame = _frame()
    before = _focus(frame)
    value = getattr(frame, method)(view, index=index, selector="day", subindex=subindex)
    assert _focus(frame) == before
    assert value == getattr(_refocus(index, subindex), method)(view)


@at_each_entry
@pytest.mark.parametrize("method", ["viewer_to_value", "summary_viewer_to_value"])
def test_a_viewer_by_index_agrees_with_the_focus(method, index, subindex):
    frame = _frame()
    before = _focus(frame)
    viewer = [{"display": "{score}"}, {"field": "name"}]
    value = getattr(frame, method)(viewer, index=index, selector="day", subindex=subindex)
    assert _focus(frame) == before
    assert value == getattr(_refocus(index, subindex), method)(viewer)


def test_a_view_with_local_values_by_index():
    view = {"display": "{extra} {score}", "local": {"extra": "L"}}
    assert _frame().view_to_value(view, index="r2") == "L 4"


def test_a_list_view_by_index():
    view = {"list": [{"field": "name"}, {"field": "score"}]}
    for method in ("view_to_value", "summary_view_to_value"):
        assert getattr(_frame(), method)(view, index="r2") == ["y", "4"]


@at_each_entry
def test_a_mapping_by_index_agrees_with_the_focus(index, subindex):
    frame = _frame()
    before = _focus(frame)
    for names in (None, ["score", "key"]):
        value = frame.mapping(names=names, index=index, selector="day", subindex=subindex)
        assert value == _refocus(index, subindex).mapping(names=names)
    assert _focus(frame) == before


def test_mappings_of_different_entries_do_not_share_a_cache_entry():
    frame = _frame()
    for _ in range(2):
        assert frame.mapping()["score"] == "1"
        assert frame.mapping(index="r1", subindex="b")["score"] == "2"
        assert frame.mapping(index="r1", subindex="c")["score"] == "3"
        assert frame.mapping(index="r2")["score"] == "4"


def test_a_write_clears_the_mappings_of_other_records():
    frame = _frame()
    assert frame.mapping(index="r2")["score"] == "4"
    frame.set_cell("r2", "score", "9", selector="day", subindex="c")
    assert frame.mapping(index="r2")["score"] == "9"


def test_changing_a_mapping_does_not_change_the_cache():
    frame = _frame()
    frame.mapping(index="r2")["name"] = "changed"
    assert frame.mapping(index="r2")["name"] == "y"


def test_the_entry_defaults_to_the_last_of_the_record_not_the_focus():
    frame = _frame()
    assert frame.view_to_value({"field": "score"}, index="r1") == "3"
    assert frame.view_to_value({"field": "score"}) == "1"


def test_a_subclass_can_change_the_default_entry():
    class First(CustomDataFrame):
        def _default_subindex(self, index, selector):
            return self.get_subindices(index=index, selector=selector)[0]

    assert _frame(First).view_to_value({"field": "score"}, index="r1") == "1"


def test_a_record_with_no_entries_reads_as_missing():
    frame = _frame()
    frame._d["writeseries"] = frame._d["writeseries"].loc[["r1"]]
    assert frame.view_to_value({"field": "score"}, index="r2") is None
    assert frame.view_to_value({"tally": TALLY}, index="r2") == "B\n\nE\n\n"
    assert frame.mapping(index="r2") == {"name": "y", "key": "r2"}


def test_a_frame_with_no_series():
    frame = CustomDataFrame(
        pd.DataFrame({"name": ["x", "y"]}, index=["r1", "r2"]), colspecs={"output": ["name"]}
    )
    assert frame.view_to_value({"field": "name"}, index="r2") == "y"
    assert frame.tally_series({}, index="r2") == []
    with pytest.raises(ValueError, match="A subindex needs a selector"):
        frame.mapping(index="r2", subindex="a")


@pytest.mark.parametrize(
    "where, error, message",
    [
        ({"index": "r9"}, KeyError, 'Index "r9" not found'),
        ({"index": "r1", "selector": "name"}, KeyError, 'Selector "name" is not a series column'),
        ({"index": "r2", "subindex": "a"}, KeyError, 'Subindex "a" not found'),
        ({"subindex": "a"}, ValueError, "needs an index"),
        ({"selector": "day"}, ValueError, "needs an index"),
    ],
)
def test_a_record_or_entry_that_is_not_there_is_an_error(where, error, message):
    frame = _frame()
    before = _focus(frame)
    for call in (frame.mapping, lambda **w: frame.view_to_value({"field": "name"}, **w), lambda **w: frame.tally_series({}, **w)):
        with pytest.raises(error, match=message):
            call(**where)
    assert _focus(frame) == before


@pytest.mark.parametrize("method", ["view_to_value", "summary_view_to_value"])
def test_a_compute_view_passes_on_its_index(method, monkeypatch):
    # Compute views do not give a value yet, with or without an index. See the backlog
    # task 2026-12-27_unfinished-filter-and-compute-views.
    calls = []

    def compute_to_value(self, *args, **where):
        calls.append(where)
        return "value"

    monkeypatch.setattr(CustomDataFrame, "compute_to_value", compute_to_value)
    getattr(_frame(), method)({"compute": {"function": "today"}}, index="r2")
    assert calls == [{"index": "r2"}]


def test_liquid_that_cannot_be_scanned_uses_the_whole_record(monkeypatch):
    def fail(display):
        raise RuntimeError

    monkeypatch.setattr("lynguine.assess.views.liquid_root_identifiers", fail)
    assert _frame().liquid_to_value("{{name}}", index="r2") == "y"


def test_subseries_by_index():
    frame = _frame()
    before = _focus(frame)
    assert frame.get_subseries(index="r2")["score"].tolist() == ["4"]
    assert list(frame.get_subindices(index="r2")) == ["c"]
    assert list(frame.get_subindices(index="r2", selector="score")) == ["4"]
    assert frame.get_subseries_values("score", index="r2").tolist() == ["4"]
    assert frame.get_subseries_values("score").tolist() == ["1", "2", "3"]
    assert _focus(frame) == before


def test_given_mappings_are_used_as_they_are():
    frame = _frame()
    assert frame.display_to_value("{name}", {"name": "given"}, index="r2") == "given"
    assert frame.mapping({"other": "name"}, index="r2") == {"other": "y"}
    assert frame.mapping(series=pd.Series({"name": "z"}, name="r5"), index="r2")["name"] == "z"


def test_subseries_values_need_a_column():
    frame = _frame()
    frame._column = None
    assert frame.get_subseries_values(index="r2") is None

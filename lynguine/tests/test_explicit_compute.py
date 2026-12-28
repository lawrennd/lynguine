"""Computes planned, run and applied by index, without the focus (CIP-0040, step 4)."""

from dataclasses import replace

import pandas as pd
import pytest

from lynguine.assess.compute import Compute
from lynguine.assess.data import CustomDataFrame


class _Counting(CustomDataFrame):
    """Records every ``set_index`` call, as a subclass with hooks there would see."""

    def set_index(self, index):
        self.__dict__.setdefault("set_index_calls", []).append(index)
        return super().set_index(index)


def _frame(cls=_Counting):
    """Record r1 has entries a and b. Record r2 has only c. The focus is r1, a."""
    frame = cls(
        pd.DataFrame(
            {
                "name": ["x", "x", "y"],
                "out": [None, None, None],
                "day": ["a", "b", "c"],
                "score": ["1", "2", "3"],
                "note": [None, None, None],
            },
            index=pd.Index(["r1", "r1", "r2"], name="key"),
        ),
        colspecs={"input": ["name"], "output": ["out"], "writeseries": ["day", "score", "note"]},
    )
    for column in ["name", "out", "day", "score", "note"]:
        frame.update_name_column_map(name=column, column=column)
    frame.compute = Compute({})
    frame.set_index("r1")
    frame.set_selector("day")
    frame.set_subindex("a")
    frame.set_column("name")
    frame.__dict__["set_index_calls"] = []
    return frame


def _focus(frame):
    return (frame._index, frame._column, frame._selector, frame._subindex)


def _spec(field, template="{{a}}", **settings):
    return {
        "function": "render_liquid",
        "field": field,
        "refresh": True,
        "args": {"template": template},
        **settings,
    }


def _notes(frame):
    return [None if pd.isna(note) else note for note in frame._d["writeseries"]["note"]]


def _outs(frame):
    return [None if pd.isna(out) else out for out in frame._d["output"]["out"]]


SOURCES = {
    "row": ({"row_args": {"a": "name"}}, "y"),
    "row series": ({"row_args": {"a": "score"}}, "3"),
    "row index": ({"row_args": {"a": "key"}}, "r2"),
    "view": ({"view_args": {"a": {"display": "{name}{score}"}}}, "y3"),
}


@pytest.mark.parametrize("field", ["out", "note"])
@pytest.mark.parametrize("source", SOURCES)
def test_run_by_index_reads_and_writes_that_record(source, field):
    settings, expected = SOURCES[source]
    frame = _frame()
    before = _focus(frame)

    frame.compute.run(frame, {"compute": _spec(field, **settings)}, index="r2")

    assert frame.get_cell("r2", field, selector="day", subindex="c") == expected
    assert _outs(frame)[0] is None
    assert _notes(frame)[:2] == [None, None]
    assert _focus(frame) == before
    assert frame.set_index_calls == []


@pytest.mark.parametrize(
    "source, column, expected",
    [
        ("subseries_args", "score", ["3"]),
        ("column_args", "score", ["1", "2", "3"]),
        ("column_args", "name", ["x", "y"]),
        ("column_args", "key", ["r1", "r2"]),
    ],
)
def test_whole_columns_are_read_by_index(source, column, expected):
    frame = _frame()
    before = _focus(frame)
    plan = frame.compute.plan(frame, _spec("out", **{source: {"a": column}}), index="r2")
    assert list(plan.kwargs["a"]) == expected
    assert _focus(frame) == before


def test_a_whole_column_is_read_as_a_subclass_reads_it():
    class Shouting(_Counting):
        def get_column_values(self):
            return [value.upper() for value in super().get_column_values()]

    frame = _frame(Shouting)
    spec = _spec("out", column_args={"a": "name"})
    for where in ({}, {"index": "r1"}, {"index": "r2"}):
        assert frame.compute.plan(frame, spec, **where).kwargs["a"] == ["X", "Y"]


@pytest.mark.parametrize("source", ["subseries_args", "column_args"])
def test_an_unknown_whole_column_raises(source):
    frame = _frame()
    with pytest.raises(KeyError, match="absent"):
        frame.compute.plan(frame, _spec("out", **{source: {"a": "absent"}}), index="r2")


def test_a_named_entry_is_read_and_written():
    frame = _frame()
    before = _focus(frame)
    spec = _spec("note", row_args={"a": "score"})
    frame.compute.run(frame, {"compute": spec}, index="r1", selector="day", subindex="b")
    assert _notes(frame) == [None, "2", None]
    assert _focus(frame) == before


def test_interleaved_plans_for_two_records():
    frame = _frame()
    compute = frame.compute
    spec = _spec("out", row_args={"a": "name"})
    plans = [compute.plan(frame, spec, index=index) for index in ("r1", "r2")]
    outcomes = [compute.call(plan) for plan in plans]
    for plan, outcome in reversed(list(zip(plans, outcomes, strict=True))):
        compute.apply(frame, plan, outcome)
    assert _outs(frame) == ["x", "y"]
    assert frame.set_index_calls == []


def test_interleaved_plans_for_two_entries_of_one_record():
    frame = _frame()
    compute = frame.compute
    spec = _spec("note", row_args={"a": "score"})
    plans = [compute.plan(frame, spec, index="r1", subindex=entry) for entry in ("a", "b")]
    for plan in reversed(plans):
        compute.apply(frame, plan, compute.call(plan))
    assert _notes(frame) == ["1", "2", None]


def test_a_plan_of_the_focus_is_applied_there_after_the_focus_moves():
    frame = _frame()
    plan = frame.compute.plan(frame, _spec("note", row_args={"a": "score"}))
    assert (plan.index, plan.selector, plan.subindex) == ("r1", "day", "a")
    frame.set_index("r2")
    frame.set_subindex("c")
    before = _focus(frame)
    frame.compute.apply(frame, plan, frame.compute.call(plan))
    assert _notes(frame) == ["1", None, None]
    assert _focus(frame) == before


def test_a_focused_plan_with_no_subindex_names_the_last_entry():
    frame = _frame()
    frame._subindex = None
    plan = frame.compute.plan(frame, _spec("note", "T"))
    assert (plan.selector, plan.subindex) == ("day", "b")
    frame.compute.apply(frame, plan, frame.compute.call(plan))
    assert _notes(frame) == [None, "T", None]


def test_a_plan_that_uses_no_series_names_no_entry():
    frame = _frame()
    for where in ({}, {"index": "r2"}):
        plan = frame.compute.plan(frame, _spec("out", row_args={"a": "name"}), **where)
        assert (plan.selector, plan.subindex) == (None, None)


@pytest.mark.parametrize("mode, expected", [("append", "old\n3"), ("prepend", "3\nold")])
def test_modes_join_to_the_value_of_that_entry(mode, expected):
    frame = _frame()
    frame.set_cell("r2", "note", "old", selector="day", subindex="c")
    before = _focus(frame)
    spec = _spec("note", row_args={"a": "score"}, mode=mode, separator="\n")
    frame.compute.run(frame, {"compute": spec}, index="r2")
    assert _notes(frame) == [None, None, expected]
    assert _focus(frame) == before


def test_a_filled_output_is_skipped_by_index():
    frame = _frame()
    frame.set_cell("r2", "out", "kept")
    spec = _spec("out", "T", refresh=False)
    assert frame.compute.plan(frame, spec, index="r2") is None
    assert frame.compute.plan(frame, spec, index="r1") is not None


def test_run_all_uses_each_record_s_own_entry_and_leaves_the_focus():
    frame = _frame()
    before = _focus(frame)
    frame.compute.run_all(frame, {"compute": _spec("note", row_args={"a": "score"})})
    assert _notes(frame) == [None, "2", "3"]
    assert _focus(frame) == before
    assert frame.set_index_calls == []


@pytest.mark.parametrize("settings", [{}, {"pre": True, "post": True}])
def test_run_all_pipeline_leaves_the_focus(settings):
    frame = _frame()
    before = _focus(frame)
    compute = Compute(
        {
            "precompute": [_spec("out", "1{{a}}", row_args={"a": "name"})],
            "compute": [_spec("out", "{{a}}2", row_args={"a": "out"})],
            "postcompute": [_spec("out", "{{a}}3", row_args={"a": "out"})],
        }
    )
    compute.run_all(frame, **settings)
    assert _outs(frame) == ["1x23", "1y23"]
    assert _focus(frame) == before
    assert frame.set_index_calls == []


def test_run_all_leaves_the_focus_when_a_compute_fails():
    frame = _frame()
    before = _focus(frame)
    with pytest.raises(ValueError, match="absent"):
        frame.compute.run_all(frame, {"compute": _spec("out", row_args={"a": "absent"})})
    assert _focus(frame) == before


def test_the_memo_tells_entries_apart():
    frame = _frame()
    spec = _spec("note", "T", memo="inputs")
    del spec["refresh"]
    for entry in ("a", "b"):
        frame.compute.run(frame, {"compute": spec}, index="r1", subindex=entry)
    assert _notes(frame) == ["T", "T", None]
    assert frame.compute.plan(frame, spec, index="r1", subindex="b") is None


def test_a_compute_adds_a_series_entry_that_is_not_there():
    frame = _frame()
    frame._d["writeseries"] = frame._d["writeseries"].loc[["r1"]]
    assert "r2" in frame.index
    before = _focus(frame)
    frame.compute.run(frame, {"compute": _spec("note", row_args={"a": "name"})}, index="r2")
    series = frame._d["writeseries"]
    assert series.loc["r2", "note"] == "y"
    assert _focus(frame) == before


@pytest.mark.parametrize("on_error", ["raise", "empty"])
def test_an_unknown_record_or_entry_raises(on_error):
    frame = _frame()
    for field, where in [
        ("out", {"index": "r9"}),
        ("note", {"index": "r9"}),
        ("note", {"index": "r2", "subindex": "a"}),
    ]:
        with pytest.raises(KeyError):
            frame.compute.plan(frame, _spec(field, "T", on_error=on_error), **where)


def test_apply_refuses_a_record_that_has_gone():
    frame = _frame()
    plan = frame.compute.plan(frame, _spec("out", "T"), index="r2")
    plan = replace(plan, index="r9")
    with pytest.raises(KeyError, match="r9"):
        frame.compute.apply(frame, plan, frame.compute.call(plan))
    assert _outs(frame) == [None, None]


def test_an_error_while_planning_is_recorded_at_that_record():
    frame = _frame()
    spec = _spec("note", row_args={"a": "absent"}, on_error="empty")
    plan = frame.compute.plan(frame, spec, index="r1", subindex="b")
    assert isinstance(plan.pre_error, ValueError)
    assert (plan.index, plan.selector, plan.subindex) == ("r1", "day", "b")


def test_function_args_are_bound_to_the_index(monkeypatch):
    frame = _frame()
    entries = [
        {"name": "inner", "function": lambda a: a, "default_args": {}},
        {"name": "outer", "function": lambda f: f(frame, row_args={"a": "score"}), "default_args": {}},
    ]
    monkeypatch.setattr(frame.compute, "_compute_functions_list", lambda: entries)
    spec = {"function": "outer", "field": "out", "refresh": True, "function_args": {"f": "inner"}}
    before = _focus(frame)
    frame.compute.run(frame, {"compute": spec}, index="r2")
    assert _outs(frame) == [None, "3"]
    assert _focus(frame) == before


@pytest.mark.parametrize("on_error", ["raise", "empty"])
def test_a_function_that_reads_the_frame_itself_needs_the_focus(monkeypatch, on_error):
    frame = _frame()
    monkeypatch.setattr(
        frame.compute,
        "prep",
        lambda settings, data: {
            "function": lambda data: data.get_value_column("name"),
            "args": {},
            "refresh": True,
        },
    )
    spec = {"function": "today", "field": "out", "refresh": True, "on_error": on_error}
    for where in ({"index": "r2"}, {"index": "r1", "subindex": "b"}):
        with pytest.raises(ValueError, match="record in focus"):
            frame.compute.plan(frame, spec, **where)
    frame.compute.run(frame, {"compute": spec}, index="r1")
    assert _outs(frame) == ["x", None]


def test_compute_to_value_passes_on_its_index():
    # It gives no value yet: see 2026-12-27_unfinished-filter-and-compute-views.
    frame = _frame()
    before = _focus(frame)
    frame.compute_to_value({"compute": _spec("out", row_args={"a": "name"})}, index="r2")
    assert _outs(frame) == [None, "y"]
    assert _focus(frame) == before


def test_entries_are_read_from_two_series_stores_joined():
    index = pd.Index(["r1", "r2"], name="key")
    frame = CustomDataFrame({}, colspecs={})
    frame._d["series"] = pd.DataFrame({"day": ["a", "c"]}, index=index)
    frame._d["writeseries"] = pd.DataFrame({"note": ["n1", "n2"]}, index=index)
    frame._colspecs = {"series": ["day"], "writeseries": ["note"]}
    assert frame.get_subseries(index="r2").to_dict("list") == {"day": ["c"], "note": ["n2"]}

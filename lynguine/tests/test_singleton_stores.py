"""Each store keeps its kind, a table or a singleton, whatever is done to the frame (CIP-0048)."""

import pandas as pd
import pytest

from lynguine.assess.data import CustomDataFrame
from lynguine.config.interface import Interface

HEADER = "id,total,note\n"
OTHER = "other,1,keep\n"


@pytest.fixture
def flow(tmp_path):
    """Load a flow with a given kind of ``output``, and read its saved file."""
    (tmp_path / "in.csv").write_text("id,a\ny,2\nx,1\n")
    (tmp_path / "params.csv").write_text("id,p\nrun,5\n")

    class Flow:
        path = tmp_path / "out.csv"

        def load(self, singleton=True, inputs=True):
            details = {"type": "csv", "directory": str(tmp_path), "index": "id"}
            interface = {
                "output": {**details, "filename": "out.csv"},
                "parameters": {**details, "filename": "params.csv", "select": "run"},
            }
            if singleton:
                interface["output"]["select"] = "only"
            if inputs:
                interface["input"] = {**details, "filename": "in.csv"}
            else:
                del interface["parameters"]
            return CustomDataFrame.from_flow(
                Interface(interface, directory=str(tmp_path), user_file="flow.yml")
            )

        def saved(self, frame):
            frame.save_flows()
            return self.path.read_text()

        def parameters(self):
            return (tmp_path / "params.csv").read_text()

    flow = Flow()
    flow.path.write_text(HEADER + OTHER + "only,3,t\n")
    return flow


@pytest.fixture
def table_flow(flow):
    flow.path.write_text(HEADER + "y,3,t\nx,4,u\n")
    return flow


def per_row(*values):
    return pd.Series(values, index=["y", "x"])


# What each change does to a singleton output. The other row in the file is always kept.
SINGLETON = {
    "nothing": (lambda f: None, HEADER + OTHER + "only,3,t\n"),
    "sort_values": (lambda f: f.sort_values("a", inplace=True), HEADER + OTHER + "only,3,t\n"),
    "sort_index": (lambda f: f.sort_index(inplace=True), HEADER + OTHER + "only,3,t\n"),
    "filter": (lambda f: f.filter(items=["x"], axis=0), HEADER + OTHER + "only,3,t\n"),
    "update": (lambda f: f.update_from_pandas(f.to_pandas()), HEADER + OTHER + "only,3,t\n"),
    "set_value_column": (lambda f: f.set_value_column(9, "total"), HEADER + OTHER + "only,9,t\n"),
    "set_cell": (lambda f: f.set_cell("x", "total", 9), HEADER + OTHER + "only,9,t\n"),
    "at": (lambda f: f.at.__setitem__(("x", "total"), 9), HEADER + OTHER + "only,9,t\n"),
    "loc": (lambda f: f.loc.__setitem__(("x", "total"), 9), HEADER + OTHER + "only,9,t\n"),
    "column = scalar": (lambda f: f.__setitem__("total", 9), HEADER + OTHER + "only,9,t\n"),
    "column = Series": (
        lambda f: f.__setitem__("total", per_row(9, 9)),
        HEADER + OTHER + "only,9,t\n",
    ),
    "add_column scalar": (
        lambda f: f.add_column("n", 7, "output"),
        "id,total,note,n\nother,1,keep,\nonly,3,t,7\n",
    ),
    "add_column Series": (
        lambda f: f.add_column("n", per_row(7, 7), "output"),
        "id,total,note,n\nother,1,keep,\nonly,3,t,7\n",
    ),
    "augment": (
        lambda f: f.augment_with_df(per_row(7, 7).to_frame("n"), {"output": ["n"]}),
        "id,total,note,n\nother,1,keep,\nonly,3,t,7\n",
    ),
}


@pytest.mark.parametrize("change, expected", SINGLETON.values(), ids=SINGLETON.keys())
def test_singleton_output(flow, change, expected):
    frame = flow.load()
    change(frame)
    assert flow.saved(frame) == expected
    assert flow.parameters() == "id,p\nrun,5\n"
    again = flow.load()
    assert isinstance(again._d["output"], pd.Series)
    assert again._d["output"].to_dict() == frame._d["output"].to_dict()


def test_drop_column_from_a_singleton(flow):
    frame = flow.load()
    frame.drop_column("note")
    assert "note" not in frame.columns
    assert frame.get_column_type("note") is None
    assert frame._d["output"].to_dict() == {"total": 3}
    # Another row uses the column, so only this row's value goes from the file.
    assert flow.saved(frame) == HEADER + OTHER + "only,3,\n"


def test_drop_column_that_no_other_row_uses(flow):
    flow.path.write_text(HEADER + "only,3,t\n")
    frame = flow.load()
    frame.drop_column("note")
    assert flow.saved(frame) == "id,total\nonly,3\n"
    assert "note" not in flow.load().columns


def test_a_dropped_column_can_be_added_again(flow):
    frame = flow.load()
    frame.drop_column("note")
    frame.add_column("note", "new", "output")
    assert flow.saved(frame) == HEADER + OTHER + "only,3,new\n"


def test_drop_column_from_parameters(flow):
    frame = flow.load()
    frame.drop_column("p")
    assert "p" not in frame.columns


TABLE = {
    "nothing": (lambda f: None, HEADER + "y,3,t\nx,4,u\n"),
    "sort_index": (lambda f: f.sort_index(inplace=True), HEADER + "x,4,u\ny,3,t\n"),
    "set_cell": (lambda f: f.set_cell("x", "total", 9), HEADER + "y,3,t\nx,9,u\n"),
    "column = Series": (
        lambda f: f.__setitem__("total", per_row(8, 9)),
        HEADER + "y,8,t\nx,9,u\n",
    ),
    "add_column": (
        lambda f: f.add_column("n", per_row(7, 8), "output"),
        "id,total,note,n\ny,3,t,7\nx,4,u,8\n",
    ),
    "augment": (
        lambda f: f.augment_with_df(per_row(7, 8).to_frame("n"), {"output": ["n"]}),
        "id,total,note,n\ny,3,t,7\nx,4,u,8\n",
    ),
    "drop_column": (lambda f: f.drop_column("note"), "id,total\ny,3\nx,4\n"),
}


@pytest.mark.parametrize("change, expected", TABLE.values(), ids=TABLE.keys())
def test_table_output(table_flow, change, expected):
    frame = table_flow.load(singleton=False)
    change(frame)
    assert isinstance(frame._d["output"], pd.DataFrame)
    assert table_flow.saved(frame) == expected


def test_output_with_no_input_keeps_the_other_rows(flow):
    frame = flow.load(inputs=False)
    assert isinstance(frame._d["output"], pd.Series)
    assert list(frame.index) == ["only"]
    assert frame.get_index() == "only"
    frame.set_value_column(9, "total")
    assert flow.saved(frame) == HEADER + OTHER + "only,9,t\n"


DIFFER = {
    "column = Series": lambda f: f.__setitem__("total", per_row(8, 9)),
    "parameter = Series": lambda f: f.__setitem__("p", per_row(8, 9)),
    "add_column": lambda f: f.add_column("n", per_row(7, 8), "output"),
    "augment": lambda f: f.augment_with_df(per_row(7, 8).to_frame("n"), {"output": ["n"]}),
    "update": lambda f: f.update_from_pandas(f.to_pandas().assign(total=[8, 9])),
}


@pytest.mark.parametrize("change", DIFFER.values(), ids=DIFFER.keys())
def test_rows_that_differ_are_refused(flow, change):
    frame = flow.load()
    before = frame.to_pandas()
    with pytest.raises(ValueError, match="not all the same"):
        change(frame)
    pd.testing.assert_frame_equal(frame.to_pandas(), before)
    assert flow.saved(frame) == HEADER + OTHER + "only,3,t\n"


def test_a_list_is_one_value(flow):
    frame = flow.load()
    frame["total"] = [8, 9]
    frame.add_column("n", [1, 2], "output")
    assert frame._d["output"]["total"] == [8, 9]
    assert frame._d["output"]["n"] == [1, 2]


NEW_FRAMES = {
    "sort_values": lambda f: f.sort_values("a"),
    "sort_index": lambda f: f.sort_index(),
    "isna": lambda f: f.isna(),
    "fillna": lambda f: f.fillna(0),
    "dropna": lambda f: f.dropna(),
    "drop_duplicates": lambda f: f.drop_duplicates(),
    "operator": lambda f: f == f,
    "apply": lambda f: f.apply(lambda column: column),
    "update": lambda f: f.update_from_pandas(f.to_pandas(), inplace=False),
}


@pytest.mark.parametrize("make", NEW_FRAMES.values(), ids=NEW_FRAMES.keys())
def test_new_frames_keep_the_kind_and_key(flow, make):
    frame = flow.load()
    new = make(frame)
    assert new is not frame
    assert isinstance(new._d["output"], pd.Series)
    assert new._d["output"].name == "only"
    assert isinstance(new._d["input"], pd.DataFrame)


def test_join_keeps_the_kind(flow):
    frame = flow.load()
    right = CustomDataFrame(per_row(7, 8).to_frame("n"))
    joined = frame.join(right)
    assert isinstance(joined._d["output"], pd.Series)
    assert joined.to_pandas()["n"].to_dict() == {"y": 7, "x": 8}


def test_set_store_refuses_the_wrong_kind(flow):
    frame = flow.load()
    table = pd.DataFrame({"total": [1, 2]}, index=["y", "x"])
    for typ in ("output", "parameters"):
        with pytest.raises(TypeError, match="singleton"):
            frame._set_store(typ, table)
    with pytest.raises(TypeError, match="table"):
        frame._set_store("input", pd.Series({"a": 1}))
    assert isinstance(frame._d["output"], pd.Series)


def test_set_store_keeps_the_row_key(flow):
    frame = flow.load()
    frame._set_store("output", pd.Series({"total": 1, "note": "n"}))
    assert frame._d["output"].name == "only"


def test_typed_reads(flow):
    frame = flow.load()
    assert frame._table("input") is frame._d["input"]
    assert frame._singleton("output") is frame._d["output"]
    with pytest.raises(TypeError, match="singleton"):
        frame._table("output")
    with pytest.raises(TypeError, match="table"):
        frame._singleton("input")


def test_a_table_assigned_over_a_singleton_is_not_saved(flow):
    frame = flow.load()
    frame._d["output"] = pd.DataFrame({"total": [1, 2]}, index=["y", "x"])
    with pytest.raises(TypeError, match="singleton"):
        frame.save_flows()
    assert flow.path.read_text() == HEADER + OTHER + "only,3,t\n"


def test_a_series_assigned_directly_is_a_singleton():
    frame = CustomDataFrame(pd.DataFrame({"a": [1, 2]}, index=["x", "y"]))
    frame._d["output"] = pd.Series({"total": 3}, name="only")
    assert frame._is_singleton_store("output")
    assert frame.to_pandas()["total"].tolist() == [3, 3]


@pytest.fixture
def parameters(tmp_path):
    """Load a flow whose parameters have no ``select:``, and read their saved file."""
    path = tmp_path / "params.csv"
    (tmp_path / "in.csv").write_text("id,a\ny,2\nx,1\n")

    def load(text, inputs):
        path.write_text(text)
        details = {"type": "csv", "directory": str(tmp_path), "index": "id"}
        interface = {"parameters": {**details, "filename": "params.csv"}}
        if inputs:
            interface["input"] = {**details, "filename": "in.csv"}
        return CustomDataFrame.from_flow(
            Interface(interface, directory=str(tmp_path), user_file="flow.yml")
        )

    load.path = path
    return load


@pytest.mark.parametrize("inputs", [True, False])
def test_parameters_keep_their_row_key(parameters, inputs):
    frame = parameters("id,p\nrun,5\n", inputs)
    frame.save_flows()
    assert parameters.path.read_text() == "id,p\nrun,5\n"


@pytest.mark.parametrize("inputs", [True, False])
def test_parameters_with_no_rows(parameters, inputs):
    frame = parameters("id,p\n", inputs)
    assert frame._d["parameters"].to_dict() == {"p": None}
    frame.save_flows()
    assert parameters.path.read_text() == "id,p\n"


@pytest.mark.parametrize("inputs", [True, False])
def test_parameters_with_several_rows_are_refused(parameters, inputs):
    with pytest.raises(ValueError, match="select:"):
        parameters("id,p\nrun,5\nother,6\n", inputs)


def test_to_flow_writes_a_singleton(flow):
    frame = flow.load()
    frame["total"] = 9
    frame.to_flow(frame.interface)
    assert flow.path.read_text() == HEADER + OTHER + "only,9,t\n"


def test_new_frames_do_not_share_their_columns(flow):
    frame = flow.load()
    frame.sort_index().drop_column("note")
    assert "note" in frame.colspecs["output"]


def test_an_outer_join_keeps_the_kind(flow):
    joined = flow.load()
    right = CustomDataFrame(pd.DataFrame({"n": [7]}, index=["z"]))
    del joined._d["parameters"], joined._colspecs["parameters"]
    joined = joined.join(right, how="outer")
    assert joined._d["output"].to_dict() == {"total": 3, "note": "t"}


ARITHMETIC = {
    "subtract": (lambda f: f - f, [0, 0], 0),
    "multiply": (lambda f: f * f, [4, 1], 9),
    "divide": (lambda f: f / f, [1, 1], 1),
    "floor divide": (lambda f: f // f, [1, 1], 1),
    "power": (lambda f: f**2, [4, 1], 9),
    "negate": (lambda f: -f, [-2, -1], -3),
    "notna": (lambda f: f.notna(), [True, True], True),
}


@pytest.mark.parametrize(
    "calculate, rows, total", ARITHMETIC.values(), ids=ARITHMETIC.keys()
)
def test_arithmetic_keeps_the_kind_and_key(flow, calculate, rows, total):
    frame = flow.load()
    frame.drop_column("note")
    new = calculate(frame)
    assert new._d["input"]["a"].tolist() == rows
    assert new._singleton("output").to_dict() == {"total": total}
    assert new._singleton("output").name == "only"


def test_dtypes_include_singleton_columns(flow):
    dtypes = flow.load().dtypes
    assert dtypes.to_dict() == {"a": "int64", "total": object, "note": object, "p": object}


def test_column_values_repeat_a_singleton_value(flow):
    frame = flow.load()
    frame.set_column("total")
    assert frame.get_column_values().to_dict() == {"y": 3, "x": 3}


def test_a_series_without_every_row_is_refused(flow):
    frame = flow.load()
    with pytest.raises(ValueError, match="does not have a value for every row"):
        frame["total"] = pd.Series([9], index=["y"])
    assert flow.saved(frame) == HEADER + OTHER + "only,3,t\n"


def test_a_series_for_a_frame_with_no_rows_keeps_the_value(flow):
    frame = flow.load()
    frame.filter(items=[], axis=0)
    assert len(frame.index) == 0
    frame["total"] = pd.Series([], dtype=object)
    assert frame._singleton("output").to_dict() == {"total": 3, "note": "t"}


def test_a_dropped_column_that_is_not_in_the_file(flow):
    frame = flow.load()
    frame.add_column("n", 7, "output")
    frame.drop_column("n")
    assert flow.saved(frame) == HEADER + OTHER + "only,3,t\n"


def test_joined_tables_leave_out_singletons(flow):
    joined = flow.load()._join_partitions(("input", "output"))
    assert joined.to_dict() == {"a": {"y": 2, "x": 1}}


def test_augment_a_series_store():
    frame = CustomDataFrame(
        pd.DataFrame({"g": ["a", "b"]}, index=["x", "x"]), colspecs={"series": ["g"]}
    )
    frame.augment_with_df(pd.DataFrame({"n": [7, 8]}, index=["x", "x"]), {"series": ["n"]})
    assert frame._table("series").to_dict("list") == {"g": ["a", "b"], "n": [7, 8]}
    assert frame.colspecs["series"] == ["g", "n"]


def test_add_a_series_to_a_cacheseries_store():
    rows = ["x", "x"]
    frame = CustomDataFrame(pd.DataFrame({"a": [1]}, index=["x"]))
    frame._set_store("cacheseries", pd.DataFrame({"g": ["a", "b"]}, index=rows))
    frame._colspecs["cacheseries"] = ["g"]
    frame["n"] = pd.Series([7, 8], index=rows)
    assert frame._table("cacheseries").to_dict("list") == {"g": ["a", "b"], "n": [7, 8]}
    assert frame.colspecs["cacheseries"] == ["g", "n"]


def test_missing_columns_are_added_to_a_new_cache_store():
    frame = CustomDataFrame(
        pd.DataFrame({"a": [1, 2]}, index=["y", "x"]), colspecs={"input": ["a"]}
    )
    frame._finalize_df(frame, {"index": "id", "columns": ["a", "n"]})
    assert frame._table("cache").to_dict() == {"n": {"y": None, "x": None}}
    assert frame.colspecs == {"input": ["a"], "cache": ["n"]}

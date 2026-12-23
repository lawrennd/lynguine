"""Row-number index and duplicate index handling (ods CIP-0009 prerequisites)."""

import pandas as pd
import pytest

from lynguine.access import io
from lynguine.assess.data import CustomDataFrame
from lynguine.config.interface import Interface

ROWS = "steps,bmi,gender\n100,20.0,0\n100,21.0,1\n200,20.0,0\n200,20.0,1\n300,25.0,0\n"


@pytest.fixture
def steps(tmp_path):
    (tmp_path / "steps.csv").write_text(ROWS, encoding="utf-8")
    return tmp_path


def _csv(filename="steps.csv", **extra):
    return {"type": "csv", "filename": filename, "directory": ".", **extra}


def _read(tmp_path, item):
    return io.read_data({"base_directory": str(tmp_path), **item})[0]


def _flow(tmp_path, **sections):
    interface = Interface(sections, directory=str(tmp_path), user_file="test.yml")
    return CustomDataFrame.from_flow(interface)


# --- row-number index --------------------------------------------------------


def test_row_number_keeps_all_rows_in_file_order(steps):
    df = _flow(steps, input=_csv(index={"type": "row_number", "name": "obs"})).to_pandas()
    assert df.index.name == "obs"
    assert list(df.index) == [0, 1, 2, 3, 4]
    assert list(df["steps"]) == [100, 100, 200, 200, 300]
    assert list(df.columns) == ["steps", "bmi", "gender"]


def test_row_number_name_defaults_to_row(steps):
    df = _flow(steps, input=_csv(index={"type": "row_number"})).to_pandas()
    assert df.index.name == "row"


def test_row_number_does_not_change_declaration(steps):
    item = {"base_directory": str(steps), **_csv(index={"type": "row_number"})}
    first, _ = io.read_data(item)
    assert item["index"] == {"type": "row_number"}
    second, _ = io.read_data(item)
    pd.testing.assert_frame_equal(first, second)


def test_row_number_name_clash_raises(steps):
    with pytest.raises(ValueError, match='already has a column called "steps"'):
        _read(steps, _csv(index={"type": "row_number", "name": "steps"}))


@pytest.mark.parametrize(
    "index, message",
    [
        ({"type": "row_numbers"}, "Unknown index type"),
        ({"type": "row_number", "start": 1}, "Unknown keys"),
        ({"type": "row_number", "name": " "}, "non-empty string"),
        ({"type": "row_number", "name": 3}, "non-empty string"),
    ],
)
def test_row_number_bad_declaration_raises(steps, index, message):
    with pytest.raises(ValueError, match=message):
        _read(steps, _csv(index=index))


def test_missing_index_error_mentions_row_number(steps):
    with pytest.raises(ValueError, match="Missing index field.*row_number"):
        _flow(steps, input=_csv())


@pytest.mark.parametrize("ftype", ["wide_flatten", "series"])
def test_row_number_unsupported_types_raise(ftype):
    with pytest.raises(ValueError, match="not supported"):
        io.read_data({"type": ftype, "index": {"type": "row_number"}})


def test_row_number_needs_a_table():
    with pytest.raises(ValueError, match="needs a table"):
        io._add_row_numbers(pd.Series([1, 2]), "row")


def test_row_number_keeps_a_named_source_index():
    df = pd.DataFrame({"a": [1, 2]}, index=pd.Index(["x", "y"], name="key"))
    out = io._add_row_numbers(df, "row")
    assert list(out["key"]) == ["x", "y"]
    assert list(out["row"]) == [0, 1]


def test_row_number_with_plugin_type(monkeypatch):
    monkeypatch.setattr(
        io, "try_read_registered_type", lambda details, ftype: pd.DataFrame({"a": [5, 5]})
    )
    df, details = io.read_data({"type": "custom", "index": {"type": "row_number"}})
    assert list(df["row"]) == [0, 1]
    assert details["index"] == "row"


def test_name_only_mapping_still_names_a_column():
    assert io.row_number_index_name({"index": {"name": "Name"}}) is None
    assert io._store_index_name({"index": {"name": "Name"}}) == "Name"
    assert io._store_index_name({"index": {"type": "row_number"}}) == "row"


def test_row_number_numbers_the_whole_vstack(steps):
    item = {
        "type": "vstack",
        "index": {"type": "row_number"},
        "specifications": [
            {"base_directory": str(steps), **_csv()},
            {"base_directory": str(steps), **_csv()},
        ],
    }
    df = _flow(steps, input=item).to_pandas()
    assert list(df.index) == list(range(10))


def test_row_number_on_first_hstack_source(steps):
    (steps / "notes.csv").write_text("row,note\n1,one\n4,four\n", encoding="utf-8")
    base = {"base_directory": str(steps)}
    item = {
        "type": "hstack",
        "index": "row",
        "specifications": [
            {**base, **_csv(index={"type": "row_number"})},
            {**base, **_csv("notes.csv", index="row")},
        ],
    }
    df = _flow(steps, input=item).to_pandas()
    assert len(df) == 5
    assert df.loc[1, "note"] == "one"
    assert df.loc[4, "note"] == "four"
    assert pd.isna(df.loc[0, "note"])


def test_row_number_joins_by_position_when_both_sources_declare_it(steps):
    (steps / "other.csv").write_text("z\n1\n2\n3\n4\n5\n", encoding="utf-8")
    base = {"base_directory": str(steps)}
    numbered = {"type": "row_number"}
    df = _flow(
        steps,
        input={
            "type": "hstack",
            "index": "row",
            "specifications": [
                {**base, **_csv(index=numbered)},
                {**base, **_csv("other.csv", index=numbered)},
            ],
        },
    ).to_pandas()
    assert list(df["z"]) == [1, 2, 3, 4, 5]


def test_row_number_on_hstack_itself_raises(steps):
    base = {"base_directory": str(steps)}
    item = {
        "type": "hstack",
        "index": {"type": "row_number"},
        "specifications": [{**base, **_csv(index="steps")}],
    }
    with pytest.raises(ValueError, match="first source"):
        io.read_data(item)
    with pytest.raises(ValueError, match="first source"):
        io.read_data({**item, "specifications": []})


def test_row_number_input_can_be_inherited(steps):
    """The composed hstack reuses the parent's numbering instead of adding another."""
    parent = steps / "parent"
    child = steps / "child"
    parent.mkdir()
    child.mkdir()
    (parent / "steps.csv").write_text(ROWS, encoding="utf-8")
    (child / "notes.csv").write_text("row,note\n3,three\n", encoding="utf-8")
    (parent / "test.yml").write_text(
        "input:\n  type: csv\n  filename: steps.csv\n"
        f"  directory: {parent}\n  index:\n    type: row_number\n"
        "  on_duplicate_index: raise\n",
        encoding="utf-8",
    )
    (child / "test.yml").write_text(
        "inherit:\n  directory: ../parent\n  filename: test.yml\n"
        "input:\n  type: csv\n  filename: notes.csv\n"
        f"  directory: {child}\n  index: row\n",
        encoding="utf-8",
    )
    interface = Interface.from_file(user_file="test.yml", directory=str(child))
    assert interface["input"]["on_duplicate_index"] == "raise"
    df = CustomDataFrame.from_flow(interface).to_pandas()
    assert len(df) == 5
    assert df.loc[3, "note"] == "three"


def test_row_number_output_saves_and_reloads(steps):
    sections = {
        "input": _csv(index={"type": "row_number"}),
        "output": _csv("scores.csv", index="row", columns=["score"]),
    }
    data = _flow(steps, **sections)
    data.set_index(3)
    data.set_column("score")
    data.set_value(7)
    data.save_flows()
    saved = pd.read_csv(steps / "scores.csv")
    assert list(saved["row"]) == [0, 1, 2, 3, 4]
    df = _flow(steps, **sections).to_pandas()
    assert len(df) == 5
    assert df.loc[3, "score"] == 7


def test_row_number_on_output_raises(steps):
    with pytest.raises(ValueError, match='cannot be declared on "output".*index: row'):
        _flow(
            steps,
            input=_csv(index={"type": "row_number"}),
            output=_csv("scores.csv", index={"type": "row_number"}, columns=["score"]),
        )


# --- duplicate index values --------------------------------------------------


def test_duplicates_are_dropped_by_default(steps):
    df = _flow(steps, input=_csv(index="steps")).to_pandas()
    assert list(df.index) == [100, 200, 300]


def test_duplicates_raise_when_asked(steps):
    with pytest.raises(ValueError) as error:
        _flow(steps, input=_csv(index="steps", on_duplicate_index="raise"))
    message = str(error.value)
    assert '"steps"' in message
    assert "2 of 5 rows" in message
    assert "100, 200" in message


def test_duplicate_examples_are_limited():
    values = pd.Index([value for value in range(8) for _ in range(2)])
    message = io.describe_duplicate_index(values, "k")
    assert "8 of 16 rows" in message
    assert "0, 1, 2, 3, 4, ..." in message


def test_unique_index_passes_raise_policy(steps):
    item = _csv(index={"type": "row_number"}, on_duplicate_index="raise")
    assert len(_flow(steps, input=item).to_pandas()) == 5


def test_raise_policy_applies_to_a_joined_source(steps):
    (steps / "left.csv").write_text("steps,a\n100,1\n200,2\n", encoding="utf-8")
    base = {"base_directory": str(steps)}
    item = {
        "type": "hstack",
        "index": "steps",
        "specifications": [
            {**base, **_csv("left.csv", index="steps")},
            {**base, **_csv(index="steps", on_duplicate_index="raise")},
        ],
    }
    with pytest.raises(ValueError, match="repeated values"):
        _flow(steps, input=item)


def test_unknown_duplicate_policy_raises(steps):
    with pytest.raises(ValueError, match="Unknown on_duplicate_index"):
        _read(steps, _csv(index="steps", on_duplicate_index="error"))


def test_raise_policy_needs_an_index(steps):
    with pytest.raises(ValueError, match='needs a declared "index"'):
        _read(steps, _csv(on_duplicate_index="raise"))


def test_index_missing_from_source_raises_instead_of_losing_rows(tmp_path):
    """Listing the index in ``columns`` used to add it empty and keep one row."""
    (tmp_path / "pace.csv").write_text("1896,4.4\n1900,4.6\n1904,5.3\n", encoding="utf-8")
    item = _csv("pace.csv", header=None, columns=["year", "pace"], index="year")
    with pytest.raises(ValueError, match='Index column "year".*no values'):
        _flow(tmp_path, input=item)

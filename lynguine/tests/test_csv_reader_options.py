"""Options of the ``type: csv`` reader and writer (ods CIP-0009)."""

import pandas as pd
import pytest

from lynguine.access import io
from lynguine.assess.data import CustomDataFrame
from lynguine.config.interface import Interface


def _item(tmp_path, content, name="data.csv", encoding="utf-8", **extra):
    (tmp_path / name).write_text(content, encoding=encoding)
    return {
        "type": "csv",
        "filename": name,
        "directory": ".",
        "base_directory": str(tmp_path),
        **extra,
    }


def _flow(tmp_path, **sections):
    interface = Interface(sections, directory=str(tmp_path), user_file="test.yml")
    return CustomDataFrame.from_flow(interface)


@pytest.fixture
def warnings(monkeypatch):
    seen = []
    monkeypatch.setattr(io.log, "warning", seen.append)
    return seen


def test_column_names_for_headerless_file(tmp_path):
    item = _item(tmp_path, "1896,4.5\n1900,4.6\n1904,5.3\n", column_names=["year", "pace"])
    df = _flow(tmp_path, input={**item, "index": "year"}).to_pandas()
    assert list(df.index) == [1896, 1900, 1904]
    assert list(df["pace"]) == [4.5, 4.6, 5.3]


def test_column_names_replace_a_header_row(tmp_path):
    item = _item(tmp_path, "note\na,b\n1,2\n", header=1, column_names=["x", "y"])
    df = io.read_csv(item)
    assert df.to_dict("list") == {"x": [1], "y": [2]}


@pytest.mark.parametrize("names", [["x"], ["x", "y", "z"]])
def test_wrong_number_of_column_names_raises(tmp_path, names):
    with pytest.raises(ValueError, match="names but .* has 2 columns"):
        io.read_csv(_item(tmp_path, "1,2\n3,4\n", column_names=names))


@pytest.mark.parametrize(
    "names, message",
    [
        ("x", "list of non-empty strings"),
        ([], "list of non-empty strings"),
        (["x", 2], "list of non-empty strings"),
        (["x", "x"], "repeated"),
    ],
)
def test_bad_column_names_raise(tmp_path, names, message):
    with pytest.raises(ValueError, match=message):
        io.read_csv(_item(tmp_path, "1,2\n", column_names=names))


def test_whitespace_file_with_leading_spaces(tmp_path):
    item = _item(tmp_path, "  1  2.5\n 10   3\n", delimiter=r"\s+", column_names=["a", "b"])
    assert io.read_csv(item).to_dict("list") == {"a": [1, 10], "b": [2.5, 3.0]}


def test_encoding(tmp_path):
    item = _item(tmp_path, "price\n£5\n", encoding="latin-1")
    with pytest.raises(UnicodeDecodeError):
        io.read_csv(item)
    assert list(io.read_csv({**item, "encoding": "latin-1"})["price"]) == ["£5"]


@pytest.mark.parametrize("encoding", ["latin-99", 8])
def test_unknown_encoding_raises(tmp_path, encoding):
    item = _item(tmp_path, "a\n1\n")
    with pytest.raises(ValueError, match="Unknown encoding"):
        io.read_csv({**item, "encoding": encoding})


def test_missing_values(tmp_path):
    item = _item(tmp_path, "a,b\n-99.99,-99.99\n1.5,\n")
    everywhere = io.read_csv({**item, "missing_values": [-99.99]})
    assert everywhere.isna().to_dict("list") == {"a": [True, False], "b": [True, True]}
    one = io.read_csv({**item, "missing_values": {"a": [-99.99]}})
    assert one.isna().to_dict("list") == {"a": [True, False], "b": [False, True]}


def test_select_columns_with_and_without_a_key(tmp_path):
    item = _item(tmp_path, "id,a,b\n7,1,2\n8,3,4\n")
    keyed = _flow(tmp_path, input={**item, "index": "id", "select_columns": ["id", "b"]})
    assert keyed.to_pandas().to_dict() == {"b": {7: 2, 8: 4}}
    numbered = _flow(
        tmp_path,
        input={**item, "index": {"type": "row_number"}, "select_columns": ["b"]},
    ).to_pandas()
    assert numbered.index.name == "row"
    assert numbered.to_dict() == {"b": {0: 2, 1: 4}}


@pytest.mark.parametrize(
    "key, meant",
    [
        ("sep", "delimiter"),
        ("na_values", "missing_values"),
        ("names", "column_names"),
        ("usecols", "select_columns"),
        ("encodng", "encoding"),
        ("column_name", "column_names"),
    ],
)
def test_likely_mistakes_are_reported(tmp_path, warnings, key, meant):
    io.read_csv(_item(tmp_path, "a\n1\n", **{key: "x"}))
    assert len(warnings) == 1
    assert f'"{key}"' in warnings[0]
    assert f'"{meant}"' in warnings[0]


def test_other_keys_are_not_reported(tmp_path, warnings):
    io.read_csv(
        _item(tmp_path, "a\n1\n", columns=["a"], mapping={}, index="a", my_app_key=1)
    )
    assert warnings == []


def test_output_encoding_round_trip(tmp_path):
    (tmp_path / "in.csv").write_text("id\n1\n2\n", encoding="utf-8")
    sections = {
        "input": {"type": "csv", "filename": "in.csv", "directory": ".", "index": "id"},
        "output": {
            "type": "csv",
            "filename": "out.csv",
            "directory": ".",
            "index": "id",
            "columns": ["note"],
            "encoding": "latin-1",
        },
    }
    data = _flow(tmp_path, **sections)
    data.set_index(2)
    data.set_column("note")
    data.set_value("café")
    data.save_flows()
    assert "café".encode("latin-1") in (tmp_path / "out.csv").read_bytes()
    assert _flow(tmp_path, **sections).to_pandas().loc[2, "note"] == "café"


def test_unencodable_text_does_not_damage_the_saved_file(tmp_path):
    item = _item(tmp_path, "a\nold\n", encoding="latin-1")
    with pytest.raises(UnicodeEncodeError):
        io.write_csv(pd.DataFrame({"a": ["日本"]}), {**item, "encoding": "latin-1"})
    assert (tmp_path / "data.csv").read_text() == "a\nold\n"


def test_column_names_cannot_be_used_for_saving(tmp_path):
    item = _item(tmp_path, "1\n2\n", column_names=["id"])
    with pytest.raises(ValueError, match="only for reading"):
        io.write_csv(pd.DataFrame({"id": [1]}), item)
    with pytest.raises(ValueError, match='cannot be declared on "output"'):
        _flow(
            tmp_path,
            input={**item, "index": "id"},
            output={**item, "filename": "out.csv", "index": "id"},
        )

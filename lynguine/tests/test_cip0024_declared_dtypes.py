"""CIP-0024 declared column dtypes."""

import pandas as pd
import pytest

from lynguine.assess.data import CustomDataFrame
from lynguine.util.dtypes import (
    DeclaredTypeError,
    apply_declared_dtypes,
    collect_interface_dtypes,
    parse_dtypes_declaration,
    propose_dtypes,
)


def test_parse_mapping_and_parquet_list():
    assert parse_dtypes_declaration({"score": "float", "name": "str"}) == {
        "score": "float",
        "name": "str",
    }
    assert parse_dtypes_declaration(
        [{"field": "score", "type": "float_type"}]
    ) == {"score": "float"}


def test_unknown_dtype_is_rejected():
    with pytest.raises(ValueError, match="Unknown dtype"):
        parse_dtypes_declaration({"score": "number"})


def test_load_cast_and_error_names_row_column_value():
    frame = pd.DataFrame({"score": ["1.5", "n/a"]}, index=["ada", "alan"])
    with pytest.raises(DeclaredTypeError, match="row 'alan', column score: expected float, got 'n/a'"):
        apply_declared_dtypes(frame, {"score": "float"}, source="marks.csv")


def test_undeclared_interface_keeps_cip0023_object_strings(tmp_path):
    path = tmp_path / "people.yml"
    path.write_text("- name: Ada\n  score: 1\n")
    interface = {
        "base_directory": str(tmp_path),
        "input": {
            "type": "yaml",
            "filename": str(path),
            "index": "name",
        },
    }
    cdf = CustomDataFrame.from_flow(interface)
    assert cdf.declared_dtypes == {}
    assert str(cdf._d["input"]["score"].dtype) in {"object", "int64", "Int64"}


def test_declared_float_load_and_get_value_none(tmp_path):
    path = tmp_path / "marks.yml"
    path.write_text("- crsid: ada\n  score: 1\n- crsid: alan\n  score:\n")
    interface = {
        "base_directory": str(tmp_path),
        "input": {
            "type": "yaml",
            "filename": str(path),
            "index": "crsid",
        },
        "dtypes": {"crsid": "str", "score": "float"},
    }
    cdf = CustomDataFrame.from_flow(interface)
    assert cdf.declared_dtypes["score"] == "float"
    cdf.set_index("ada")
    cdf.set_column("score")
    assert cdf.get_value() == 1.0
    cdf.set_index("alan")
    assert cdf.get_value() is None


def test_set_value_rejects_undeclared_upcast(tmp_path):
    path = tmp_path / "marks.yml"
    path.write_text("- crsid: ada\n  name: Ada\n")
    out = tmp_path / "out.yml"
    out.write_text("- crsid: ada\n  score: 1.0\n")
    interface = {
        "base_directory": str(tmp_path),
        "output": {
            "type": "yaml",
            "filename": str(out),
            "index": "crsid",
            "columns": ["score"],
        },
        "input": {
            "type": "yaml",
            "filename": str(path),
            "index": "crsid",
        },
        "dtypes": {"score": "float"},
    }
    cdf = CustomDataFrame.from_flow(interface)
    cdf.set_index("ada")
    cdf.set_column("score")
    cdf.set_value(3)
    assert cdf.get_value() == 3.0
    with pytest.raises(DeclaredTypeError, match="expected float"):
        cdf.set_value("n/a")


def test_propose_dtypes_drafts_review_block():
    frame = pd.DataFrame({"score": [1.0, 2.5], "name": ["Ada", "Alan"]})
    assert propose_dtypes(frame) == {"score": "float", "name": "str"}


def test_compute_dtype_merges_into_interface_map():
    declared = collect_interface_dtypes(
        {
            "dtypes": {"score": "float"},
            "compute": [{"field": "word_count", "function": "word_count", "dtype": "int"}],
        }
    )
    assert declared == {"score": "float", "word_count": "int"}


def test_existing_parquet_dtypes_list_still_writes(tmp_path):
    pytest.importorskip("pyarrow")
    import pyarrow.parquet as pq

    from lynguine.access.io import write_parquet

    frame = pd.DataFrame({"volume": [362, "R16"]})
    details = {
        "type": "parquet",
        "filename": str(tmp_path / "phrases.parquet"),
        "dtypes": [{"field": "volume", "type": "str_type"}],
    }
    write_parquet(frame, details)
    assert pq.read_schema(str(tmp_path / "phrases.parquet")).field("volume").type == "string"


def test_interface_mapping_writes_typed_parquet(tmp_path):
    pytest.importorskip("pyarrow")
    import pyarrow.parquet as pq

    src = tmp_path / "marks.yml"
    src.write_text("- crsid: ada\n  score: 1.5\n")
    out = tmp_path / "marks.parquet"
    interface = {
        "base_directory": str(tmp_path),
        "input": {"type": "yaml", "filename": str(src), "index": "crsid"},
        "output": {
            "type": "parquet",
            "filename": str(out),
            "index": "crsid",
            "columns": ["score"],
        },
        "dtypes": {"crsid": "str", "score": "float"},
    }
    cdf = CustomDataFrame.from_flow(interface)
    cdf.to_flow(interface)
    assert pq.read_schema(str(out)).field("score").type == "double"


def test_hstack_conflicting_declared_types_error(tmp_path):
    left = tmp_path / "left.yml"
    right = tmp_path / "right.yml"
    left.write_text("- id: a\n  score: 1\n")
    right.write_text("- id: a\n  score: 2.5\n")
    interface = {
        "base_directory": str(tmp_path),
        "input": {
            "type": "hstack",
            "specifications": [
                {
                    "type": "yaml",
                    "filename": str(left),
                    "index": "id",
                    "dtypes": {"score": "int"},
                },
                {
                    "type": "yaml",
                    "filename": str(right),
                    "index": "id",
                    "dtypes": {"score": "float"},
                },
            ],
            "index": "id",
        },
    }
    with pytest.raises(ValueError, match='Column "score" has conflicting declared types'):
        CustomDataFrame.from_flow(interface)


def test_excel_write_honours_declared_float(tmp_path):
    pytest.importorskip("xlsxwriter")
    from lynguine.access.io import write_excel

    out = tmp_path / "marks.xlsx"
    frame = pd.DataFrame({"crsid": ["ada"], "score": [1.5]})
    write_excel(
        frame,
        {
            "filename": str(out),
            "sheet": "Sheet1",
            "dtypes": {"score": "float"},
            "_logical_dtypes": {"score": "float"},
        },
    )
    loaded = pd.read_excel(out)
    assert float(loaded.loc[0, "score"]) == 1.5


def test_yaml_write_uses_null_for_missing_declared_float(tmp_path):
    src = tmp_path / "marks.yml"
    src.write_text("- crsid: ada\n  score:\n")
    out = tmp_path / "out.yml"
    interface = {
        "base_directory": str(tmp_path),
        "input": {"type": "yaml", "filename": str(src), "index": "crsid"},
        "output": {
            "type": "yaml",
            "filename": str(out),
            "index": "crsid",
            "columns": ["crsid", "score"],
        },
        "dtypes": {"score": "float"},
    }
    cdf = CustomDataFrame.from_flow(interface)
    cdf.to_flow(interface)
    text = out.read_text()
    assert "score:" in text
    assert "nan" not in text.lower()

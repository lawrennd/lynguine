"""Cover CIP-0024 declared-dtype helpers and writer call sites."""

from __future__ import annotations

import datetime

import numpy as np
import pandas as pd
import pytest

from lynguine.access.io import extract_dtypes, write_excel, write_parquet, write_yaml
from lynguine.util.dataframe import to_store_dtypes
from lynguine.util.dtypes import (
    DeclaredTypeError,
    apply_declared_dtypes,
    cast_value,
    coerce_write_value,
    collect_interface_dtypes,
    merge_dtype_maps,
    normalise_logical_type,
    parquet_list_from_declared,
    parse_dtypes_declaration,
    propose_dtypes,
    view_missing,
    yaml_ready_value,
)


def test_normalise_and_parse_reject_invalid_declarations():
    assert normalise_logical_type(" float_type ") == "float"
    with pytest.raises(ValueError, match="must be a string"):
        normalise_logical_type(1)
    with pytest.raises(ValueError, match="must include"):
        parse_dtypes_declaration([{"field": "score"}])
    with pytest.raises(ValueError, match="must be a mapping"):
        parse_dtypes_declaration("score: float")
    assert parse_dtypes_declaration(None) == {}


def test_collect_and_merge_dtype_maps():
    assert collect_interface_dtypes(None) == {}
    assert collect_interface_dtypes({"compute": "skip"}) == {}
    with pytest.raises(ValueError, match="declared as float"):
        collect_interface_dtypes(
            {
                "dtypes": {"score": "float"},
                "compute": [{"field": "score", "dtype": "int"}],
            }
        )
    assert merge_dtype_maps({"score": "any"}, {"score": "float"}, None) == {
        "score": "float"
    }
    with pytest.raises(ValueError, match="conflicting declared types"):
        merge_dtype_maps({"score": "int"}, {"score": "float"})


def test_cast_value_covers_logical_types_and_errors():
    assert cast_value(None, "any", column="x") is None
    assert cast_value("keep", "any", column="x") == "keep"
    assert pd.isna(cast_value(None, "int", column="n"))
    assert pd.isna(cast_value(pd.NA, "bool", column="flag"))
    assert pd.isna(cast_value(None, "date", column="day"))
    assert np.isnan(cast_value(None, "float", column="score"))
    assert cast_value(None, "str", column="name") is None

    assert cast_value(3, "str", column="name") == "3"
    with pytest.raises(DeclaredTypeError, match="expected str"):
        cast_value(3, "str", column="name", for_write=True)

    assert cast_value(np.int64(4), "int", column="n") == 4
    assert cast_value(4.0, "int", column="n") == 4
    assert cast_value(" 5 ", "int", column="n") == 5
    assert cast_value("6.0", "int", column="n") == 6
    with pytest.raises(DeclaredTypeError, match="expected int"):
        cast_value(True, "int", column="n")
    with pytest.raises(DeclaredTypeError, match="expected int"):
        cast_value("n/a", "int", column="n")
    with pytest.raises(DeclaredTypeError, match="expected int"):
        cast_value("1.5", "int", column="n")
    with pytest.raises(DeclaredTypeError, match="expected int"):
        cast_value(["1"], "int", column="n")

    assert cast_value(2, "float", column="score") == 2.0
    assert cast_value(" 3.5 ", "float", column="score") == 3.5
    with pytest.raises(DeclaredTypeError, match="expected float"):
        cast_value(True, "float", column="score")
    with pytest.raises(DeclaredTypeError, match="expected float"):
        cast_value("n/a", "float", column="score")
    with pytest.raises(DeclaredTypeError, match="expected float"):
        cast_value(["1"], "float", column="score")
    with pytest.raises(DeclaredTypeError, match="expected float"):
        cast_value(True, "float", column="score", for_write=True)

    assert cast_value(True, "bool", column="flag") is True
    assert cast_value(0, "bool", column="flag") is False
    assert cast_value(1.0, "bool", column="flag") is True
    assert cast_value(" True ", "bool", column="flag") is True
    assert cast_value("0", "bool", column="flag") is False
    with pytest.raises(DeclaredTypeError, match="expected bool"):
        cast_value("yes", "bool", column="flag")

    day = datetime.date(2024, 1, 2)
    stamp = datetime.datetime(2024, 1, 2, 3, 4, 5)
    assert cast_value(stamp, "date", column="day") == datetime.datetime(2024, 1, 2)
    assert cast_value(day, "datetime", column="when") == datetime.datetime(2024, 1, 2)
    assert cast_value(pd.Timestamp("2024-01-02 03:04:05"), "datetime", column="when") == stamp
    assert cast_value("2024-01-02T03:04:05Z", "datetime", column="when").year == 2024
    assert cast_value("2024-01-02 extra", "date", column="day") == datetime.datetime(2024, 1, 2)
    with pytest.raises(DeclaredTypeError, match="expected date"):
        cast_value("not-a-date", "date", column="day")
    with pytest.raises(DeclaredTypeError, match="expected datetime"):
        cast_value(12, "datetime", column="when")

    assert cast_value({"a": 1}, "structured", column="payload") == {"a": 1}
    assert cast_value('{"a": 1}', "structured", column="payload") == {"a": 1}
    assert cast_value("[1, 2]", "structured", column="payload") == [1, 2]
    with pytest.raises(DeclaredTypeError, match="expected structured"):
        cast_value("{", "structured", column="payload")
    with pytest.raises(DeclaredTypeError, match="expected structured"):
        cast_value("1", "structured", column="payload")
    with pytest.raises(DeclaredTypeError, match="expected structured"):
        cast_value(1, "structured", column="payload")

    with pytest.raises(DeclaredTypeError, match="source marks.csv, row 'ada', column score"):
        cast_value("n/a", "float", column="score", source="marks.csv", row="ada")


def test_apply_declared_dtypes_series_frame_and_passthrough():
    assert apply_declared_dtypes(None, {"score": "float"}) is None
    frame = pd.DataFrame({"score": [1], "name": ["Ada"]})
    assert apply_declared_dtypes(frame, {}) is frame
    assert apply_declared_dtypes("not-a-frame", {"score": "float"}) == "not-a-frame"

    series = pd.Series({"score": "1.5", "name": "Ada"}, name="ada", dtype=object)
    cast_series = apply_declared_dtypes(series, {"score": "float", "missing": "int"})
    assert cast_series["score"] == 1.5
    assert series["score"] == "1.5"

    typed = apply_declared_dtypes(
        pd.DataFrame(
            {
                "n": ["1", None],
                "flag": ["true", None],
                "score": ["1.5", None],
                "when": ["2024-01-02", None],
                "payload": ['{"a": 1}', None],
                "skip": [1, 2],
            }
        ),
        {
            "n": "int",
            "flag": "bool",
            "score": "float",
            "when": "datetime",
            "payload": "structured",
            "absent": "str",
        },
    )
    assert str(typed["n"].dtype) == "Int64"
    assert str(typed["flag"].dtype) == "boolean"
    assert str(typed["score"].dtype) == "float64"
    assert str(typed["when"].dtype).startswith("datetime64")
    assert typed.loc[0, "payload"] == {"a": 1}
    assert list(typed["skip"]) == [1, 2]


def test_view_write_parquet_yaml_and_propose_helpers():
    assert view_missing(None, "float") is None
    assert view_missing(1.5, "float") == 1.5
    assert view_missing(None) is None
    assert coerce_write_value(3, None, column="score") == 3
    assert coerce_write_value(3, "any", column="score") == 3
    assert coerce_write_value(3, "float", column="score") == 3.0
    assert coerce_write_value(3, "int", column="n") == 3

    assert parquet_list_from_declared(
        {"name": "str", "n": "int", "score": "float", "flag": "bool", "when": "datetime"}
    ) == [
        {"field": "name", "type": "str_type"},
        {"field": "n", "type": "int_type"},
        {"field": "score", "type": "float_type"},
        {"field": "flag", "type": "bool_type"},
    ]

    series_proposal = propose_dtypes(pd.Series({"score": 1.0, "name": "Ada"}))
    assert series_proposal["score"] == "float"
    assert propose_dtypes(pd.DataFrame({"empty": [None, pd.NA]})) == {"empty": "any"}
    assert propose_dtypes(pd.DataFrame({"flag": [True, False]})) == {"flag": "bool"}
    assert propose_dtypes(pd.DataFrame({"n": [1, 2]})) == {"n": "int"}
    assert propose_dtypes(
        pd.DataFrame({"when": [datetime.datetime(2024, 1, 2), pd.Timestamp("2024-01-03")]})
    ) == {"when": "datetime"}
    assert propose_dtypes(pd.DataFrame({"payload": [{"a": 1}, [1]]})) == {
        "payload": "structured"
    }
    assert propose_dtypes(pd.DataFrame({"mixed": [1, "a"]})) == {"mixed": "any"}

    assert yaml_ready_value(None, "float") is None
    assert yaml_ready_value(datetime.datetime(2024, 1, 2, 3, 4), "date") == "2024-01-02"
    assert yaml_ready_value(pd.Timestamp("2024-01-02"), "date") == "2024-01-02"
    assert yaml_ready_value(datetime.date(2024, 1, 2), "date") == "2024-01-02"
    assert yaml_ready_value(pd.Timestamp("2024-01-02 03:04:05"), "datetime").startswith(
        "2024-01-02"
    )
    assert yaml_ready_value(datetime.datetime(2024, 1, 2, 3, 4, 5), "datetime").startswith(
        "2024-01-02"
    )
    assert yaml_ready_value("4", "int") == 4
    assert yaml_ready_value("1.5", "float") == 1.5
    assert yaml_ready_value(1, "bool") is True
    assert yaml_ready_value("Ada", "str") == "Ada"
    assert yaml_ready_value(True, "int") is True


def test_cast_value_unknown_logical_returns_original(monkeypatch):
    monkeypatch.setattr(
        "lynguine.util.dtypes.normalise_logical_type", lambda name: "mystery"
    )
    assert cast_value("keep", "mystery", column="x") == "keep"


def test_to_store_dtypes_applies_declared_map():
    frame = pd.DataFrame({"score": ["1.5"], "name": ["Ada"]})
    out = to_store_dtypes(frame, declared={"score": "float"})
    assert out.loc[0, "score"] == 1.5
    assert frame.loc[0, "score"] == "1.5"


def test_extract_dtypes_and_writers_use_logical_mapping(tmp_path):
    mapped = extract_dtypes(
        {"dtypes": {"name": "str", "n": "int", "score": "float", "flag": "bool", "when": "date"}}
    )
    assert mapped["name"] is str
    assert mapped["score"] is float
    assert "when" not in mapped

    pytest.importorskip("xlsxwriter")
    excel = tmp_path / "typed.xlsx"
    write_excel(
        pd.DataFrame({"score": ["1.5"]}),
        {
            "filename": str(excel),
            "sheet": "Sheet1",
            "dtypes": {"score": "float"},
        },
    )
    loaded = pd.read_excel(excel)
    assert float(loaded.loc[0, "score"]) == 1.5

    yaml_path = tmp_path / "typed.yml"
    write_yaml(
        pd.DataFrame({"crsid": ["ada"], "score": [np.nan], "when": [pd.Timestamp("2024-01-02")]}),
        {
            "filename": str(yaml_path),
            "dtypes": {"score": "float", "when": "date"},
        },
    )
    text = yaml_path.read_text()
    assert "score:" in text
    assert "nan" not in text.lower()

    pytest.importorskip("pyarrow")
    import pyarrow as pa
    import pyarrow.parquet as pq

    import lynguine.access.io as io

    assert io._declared_parquet_types(None, pa) == {}
    declared = io._declared_parquet_types(
        {"dtypes": {"day": "date", "when": "datetime", "payload": "structured"}},
        pa,
    )
    assert "timestamp" in str(declared["day"])
    assert "timestamp" in str(declared["when"])
    assert str(declared["payload"]) == "string"
    parquet = tmp_path / "typed.parquet"
    write_parquet(
        pd.DataFrame(
            {
                "when": [datetime.datetime(2024, 1, 2, 3, 4, 5)],
                "payload": [{"a": 1}],
            }
        ),
        {
            "filename": str(parquet),
            "dtypes": {"when": "datetime", "payload": "structured"},
        },
    )
    schema = pq.read_schema(str(parquet))
    assert str(schema.field("payload").type) == "string"
    assert "timestamp" in str(schema.field("when").type)

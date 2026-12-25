"""CIP-0023: explicit store string dtype and missing-value policy."""

from contextlib import contextmanager

import pandas as pd
import pytest

from lynguine.access.io import read_csv, read_parquet, write_parquet
from lynguine.assess.data import CustomDataFrame
from lynguine.util.dataframe import (
    is_pandas_string_dtype,
    to_store_dtypes,
)


@contextmanager
def pandas_future_defaults():
    """Opt pandas 2.3 into pandas 3 string inference and copy-on-write."""
    major = int(str(pd.__version__).split(".", 1)[0])
    if major >= 3:
        yield True
        return
    keys = ("future.infer_string", "mode.copy_on_write")
    previous = {}
    enabled = True
    for key in keys:
        try:
            previous[key] = pd.get_option(key)
            pd.set_option(key, True)
        except Exception:
            enabled = False
            break
    try:
        yield enabled
    finally:
        for key, value in previous.items():
            try:
                pd.set_option(key, value)
            except Exception:
                pass


def test_to_store_dtypes_converts_string_dtype_and_none_missing():
    source = pd.DataFrame(
        {
            "name": pd.Series(["Ada", None, "Grace"], dtype="string"),
            "score": [1, 2, 3],
        }
    )
    original_dtype = source["name"].dtype
    out = to_store_dtypes(source)
    assert source["name"].dtype == original_dtype
    assert out["name"].dtype == object
    assert out["name"].tolist() == ["Ada", None, "Grace"]
    assert out["name"].iloc[1] is None
    assert out["score"].dtype == source["score"].dtype


def test_to_store_dtypes_is_noop_for_object_and_numeric():
    source = pd.DataFrame(
        {"name": pd.Series(["Ada", None], dtype=object), "n": [1, 2]}
    )
    out = to_store_dtypes(source)
    assert out is source
    assert out["name"].dtype == object


def test_customdataframe_normalises_string_columns_on_construction():
    frame = pd.DataFrame(
        {"name": pd.Series(["Ada", None], dtype="string"), "n": [1, 2]}
    )
    store = CustomDataFrame(frame)
    stored = store.to_pandas()
    assert stored["name"].dtype == object
    assert stored["name"].iloc[1] is None


def test_set_value_heterogeneous_writes_into_string_loaded_column():
    store = CustomDataFrame(
        pd.DataFrame(
            {
                "id": ["a", "b"],
                "note": pd.Series(["x", "y"], dtype="string"),
            }
        )
    )
    store.set_index(0)
    store.set_column("note")
    store.set_value(3)
    assert store.get_value() == 3
    store.set_index(1)
    store.set_value(2.5)
    assert store.get_value() == 2.5
    store.set_value({"k": 1})
    assert store.get_value() == {"k": 1}
    store.set_value(["l"])
    assert store.get_value() == ["l"]
    store.set_value(None)
    assert store.get_value() is None
    assert store.to_pandas()["note"].dtype == object


def test_read_csv_string_column_is_object_with_none_missing(tmp_path):
    path = tmp_path / "rows.csv"
    path.write_text("name,score\nAda,1\n,2\n", encoding="utf-8")
    loaded = read_csv(
        {
            "filename": path.name,
            "directory": ".",
            "base_directory": str(tmp_path),
        }
    )
    assert loaded["name"].dtype == object
    assert loaded["name"].iloc[0] == "Ada"
    assert loaded["name"].iloc[1] is None or pd.isna(loaded["name"].iloc[1])


def test_parquet_none_round_trip_keeps_none(tmp_path):
    pytest.importorskip("pyarrow")
    details = {
        "type": "parquet",
        "filename": "notes.parquet",
        "directory": str(tmp_path),
    }
    table = pd.DataFrame(
        {
            "name": pd.Series(["Ada", None, "Grace"], dtype=object),
            "note": pd.Series(["x", None, "z"], dtype=object),
        }
    )
    write_parquet(table, details)
    loaded = read_parquet(details)
    assert loaded["note"].dtype == object
    assert loaded["note"].iloc[1] is None
    assert loaded["name"].iloc[1] is None


def test_future_infer_string_csv_and_store_writes(tmp_path):
    with pandas_future_defaults() as enabled:
        if not enabled:
            pytest.skip("pandas future.infer_string is not available")
        inferred = pd.DataFrame({"name": ["Ada", None]})
        assert is_pandas_string_dtype(inferred["name"].dtype)
        path = tmp_path / "rows.csv"
        path.write_text("name\nAda\n\n", encoding="utf-8")
        loaded = read_csv(
            {
                "filename": path.name,
                "directory": ".",
                "base_directory": str(tmp_path),
            }
        )
        assert loaded["name"].dtype == object
        store = CustomDataFrame(inferred)
        store.set_index(store.index[0])
        store.set_column("name")
        store.set_value(["l"])
        assert store.get_value() == ["l"]
        store.set_value(None)
        assert store.get_value() is None

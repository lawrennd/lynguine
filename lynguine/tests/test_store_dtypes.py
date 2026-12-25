"""CIP-0023: explicit store string dtype and missing-value policy."""

import importlib.util
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from lynguine.access import io as access_io
from lynguine.access.io import read_csv, read_parquet, read_stack, write_parquet
from lynguine.assess.data import CustomDataFrame
from lynguine.util import dataframe as dataframe_util
from lynguine.util.dataframe import (
    is_missing_store_value,
    is_pandas_string_dtype,
    to_store_dtypes,
    upcast_string_column,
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


def test_is_missing_store_value_covers_markers_and_containers():
    assert is_missing_store_value(None) is True
    assert is_missing_store_value(pd.NA) is True
    assert is_missing_store_value(pd.NaT) is True
    assert is_missing_store_value(float("nan")) is True
    assert is_missing_store_value(np.float64("nan")) is True
    assert is_missing_store_value(0.0) is False
    assert is_missing_store_value(["x"]) is False
    assert is_missing_store_value({"k": 1}) is False
    assert is_missing_store_value("Ada") is False


def test_is_missing_store_value_ignores_nat_lookup_errors(monkeypatch):
    class PandasProxy:
        NA = pd.NA

        @property
        def NaT(self):
            raise TypeError("NaT unavailable")

    monkeypatch.setattr(dataframe_util, "pd", PandasProxy())
    assert is_missing_store_value("Ada") is False


def test_is_pandas_string_dtype_false_when_stringdtype_missing(monkeypatch):
    monkeypatch.delattr(dataframe_util.pd, "StringDtype", raising=False)
    assert is_pandas_string_dtype("string") is False


def test_is_pandas_string_dtype_false_when_is_dtype_raises(monkeypatch):
    class Boom:
        @staticmethod
        def is_dtype(dtype):
            raise TypeError("bad dtype")

    monkeypatch.setattr(dataframe_util.pd, "StringDtype", Boom)
    assert is_pandas_string_dtype("string") is False


def test_to_store_dtypes_rejects_non_dataframe():
    with pytest.raises(TypeError, match="expects a pandas DataFrame"):
        to_store_dtypes(["Ada"])


def test_upcast_string_column_ignores_missing_targets():
    frame = pd.DataFrame({"name": pd.Series(["Ada"], dtype="string")})
    upcast_string_column(frame, "absent")
    upcast_string_column(object(), "name")
    assert is_pandas_string_dtype(frame["name"].dtype)


def test_store_frame_leaves_non_dataframe_results_unchanged():
    series = pd.Series(["Ada"], dtype="string")
    assert access_io._store_frame(series) is series


def test_read_stack_normalises_string_columns(mocker):
    left = pd.DataFrame({"name": pd.Series(["Ada"], dtype="string")})
    right = pd.DataFrame({"score": [1]})
    mocker.patch(
        "lynguine.access.io.read_data",
        side_effect=[(left, {}), (right, {})],
    )
    out = read_stack(
        {
            "type": "stack",
            "specifications": [{"type": "left"}, {"type": "right"}],
        }
    )
    assert out["name"].dtype == object
    assert out["name"].iloc[0] == "Ada"
    assert out["score"].iloc[0] == 1


def test_series_duplicate_rows_upcast_string_column():
    index = pd.Index([pd.Timestamp("2023-01-01")], name="date")
    store = CustomDataFrame(
        pd.DataFrame({"day": ["Sunday"]}, index=index),
        colspecs={"input": ["day"]},
    )
    series = pd.DataFrame(
        {"product": ["A", "A"], "note": ["x", "y"]},
        index=pd.Index(
            [pd.Timestamp("2023-01-01"), pd.Timestamp("2023-01-01")],
            name="date",
        ),
    )
    series["note"] = series["note"].astype("string")
    store.augment_with_df(series, colspecs={"series": ["product", "note"]})
    store.set_selector("product")
    store.set_index(pd.Timestamp("2023-01-01"))
    store.set_column("note")
    store.set_subindex("A")
    store.set_value(["kept"])
    written = store._d["series"]["note"]
    assert written.dtype == object
    assert written.iloc[-1] == ["kept"]


def test_enable_pandas_future_options_sets_or_ignores(monkeypatch):
    path = Path(__file__).with_name("conftest.py")
    spec = importlib.util.spec_from_file_location("lynguine_test_conftest", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    monkeypatch.setenv("LYNGUINE_PANDAS_FUTURE", "1")
    seen = []

    def record(key, value):
        seen.append((key, value))

    monkeypatch.setattr(module.pd, "set_option", record)
    module._enable_pandas_future_options()
    assert seen == [
        ("future.infer_string", True),
        ("mode.copy_on_write", True),
    ]

    def boom(key, value):
        raise ValueError("option unavailable")

    monkeypatch.setattr(module.pd, "set_option", boom)
    module._enable_pandas_future_options()


def test_pandas_future_defaults_sets_and_restores_on_pandas_2(monkeypatch):
    monkeypatch.setattr(pd, "__version__", "2.3.3")
    options = {"future.infer_string": False, "mode.copy_on_write": False}

    def get_option(key):
        return options[key]

    def set_option(key, value):
        options[key] = value

    monkeypatch.setattr(pd, "get_option", get_option)
    monkeypatch.setattr(pd, "set_option", set_option)
    with pandas_future_defaults() as enabled:
        assert enabled is True
        assert options["future.infer_string"] is True
        assert options["mode.copy_on_write"] is True
    assert options["future.infer_string"] is False
    assert options["mode.copy_on_write"] is False


def test_pandas_future_defaults_disables_when_options_missing(monkeypatch):
    monkeypatch.setattr(pd, "__version__", "2.3.3")

    def boom(key):
        raise ValueError("missing option")

    monkeypatch.setattr(pd, "get_option", boom)
    with pandas_future_defaults() as enabled:
        assert enabled is False


def test_pandas_future_defaults_restore_ignores_option_errors(monkeypatch):
    monkeypatch.setattr(pd, "__version__", "2.3.3")
    options = {"future.infer_string": False, "mode.copy_on_write": False}

    def get_option(key):
        return options[key]

    def set_option(key, value):
        if value is False:
            raise ValueError("cannot restore")
        options[key] = value

    monkeypatch.setattr(pd, "get_option", get_option)
    monkeypatch.setattr(pd, "set_option", set_option)
    with pandas_future_defaults() as enabled:
        assert enabled is True


def test_future_infer_string_skips_when_defaults_unavailable(monkeypatch, tmp_path):
    import sys

    @contextmanager
    def unavailable():
        yield False

    module = sys.modules[test_future_infer_string_csv_and_store_writes.__module__]
    monkeypatch.setattr(module, "pandas_future_defaults", unavailable)
    with pytest.raises(pytest.skip.Exception):
        test_future_infer_string_csv_and_store_writes(tmp_path)

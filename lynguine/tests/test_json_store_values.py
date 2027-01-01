"""A JSON store holds dates, missing values and arrays as valid JSON.

Backlog: 2026-12-29_json-store-cannot-hold-dates.
"""
import datetime
import json

import numpy as np
import pandas as pd
import pytest

from lynguine.access import io
from lynguine.assess.data import CustomDataFrame


def _details(path, **extra):
    return {
        "type": "json",
        "filename": path.name,
        "directory": str(path.parent),
        "base_directory": str(path.parent),
        **extra,
    }


def _strict_load(path):
    """Load JSON, and refuse ``NaN`` and ``Infinity``, which Python would accept."""

    def refuse(name):
        raise AssertionError(f"{name} is not valid JSON")

    return json.loads(path.read_text(), parse_constant=refuse)


UTC = datetime.UTC
CASES = {
    "timestamp": (pd.Timestamp("2027-01-01 09:30"), "2027-01-01T09:30:00"),
    "timestamp-zone": (
        pd.Timestamp("2027-01-01 09:30", tz="UTC"),
        "2027-01-01T09:30:00+00:00",
    ),
    "datetime": (datetime.datetime(2027, 1, 1, 9, 30), "2027-01-01T09:30:00"),
    "datetime-zone": (
        datetime.datetime(2027, 1, 1, 9, 30, tzinfo=UTC),
        "2027-01-01T09:30:00+00:00",
    ),
    "date": (datetime.date(2027, 1, 1), "2027-01-01"),
    "time": (datetime.time(9, 30), "09:30:00"),
    "datetime64": (np.datetime64("2027-01-01T09:30"), "2027-01-01T09:30:00"),
    "NaT": (pd.NaT, None),
    "datetime64-NaT": (np.datetime64("NaT"), None),
    "NaN": (float("nan"), None),
    "numpy-NaN": (np.float32("nan"), None),
    "NA": (pd.NA, None),
    "None": (None, None),
    "array": (np.array([0.5, np.nan]), [0.5, None]),
    "array-2d": (np.array([[1, 2], [3, 4]]), [[1, 2], [3, 4]]),
    "array-dates": (np.array(["2027-01-01"], "datetime64[D]"), ["2027-01-01"]),
    "numpy-int": (np.int64(3), 3),
    "numpy-float": (np.float32(0.5), 0.5),
    "numpy-bool": (np.False_, False),
    "nested": (
        {"when": [datetime.date(2027, 1, 1), float("nan")], "n": (1, 2)},
        {"when": ["2027-01-01", None], "n": [1, 2]},
    ),
    "text": ("2027-01-01", "2027-01-01"),
    "int": (1, 1),
    "bool": (True, True),
}


@pytest.fixture(params=CASES, ids=str)
def case(request):
    return CASES[request.param]


def test_table_cell(tmp_path, case):
    value, expected = case
    path = tmp_path / "store.json"
    frame = pd.DataFrame({"m": pd.Series([value, "other"], dtype=object)})
    io.write_json(frame, _details(path))
    assert _strict_load(path) == [{"m": expected}, {"m": "other"}]


def test_directory_of_files(tmp_path, case):
    """Missing values are left out of these files, as before."""
    value, expected = case
    frame = pd.DataFrame({
        "name": ["a.json"],
        "root": [str(tmp_path)],
        "folder": ["out"],
        "kept": ["x"],
        "m": pd.Series([value], dtype=object),
    })
    io.write_json_directory(
        frame,
        {
            "base_directory": str(tmp_path),
            "store_fields": {"filename": "name", "directory": "folder", "root": "root"},
        },
    )
    written = _strict_load(tmp_path / "out" / "a.json")
    assert written == {"kept": "x"} | ({} if expected is None else {"m": expected})


def test_datetime_column(tmp_path):
    path = tmp_path / "store.json"
    frame = pd.DataFrame({"m": pd.to_datetime(["2027-01-01 09:30", None])})
    io.write_json(frame, _details(path))
    assert _strict_load(path) == [{"m": "2027-01-01T09:30:00"}, {"m": None}]


def test_dates_are_read_back_as_text(tmp_path):
    path = tmp_path / "store.json"
    frame = pd.DataFrame({"m": [pd.Timestamp("2027-01-01 09:30")]})
    io.write_json(frame, _details(path))
    assert io.read_json(_details(path))["m"].tolist() == ["2027-01-01T09:30:00"]


def test_saving_again_gives_the_same_file(tmp_path):
    path = tmp_path / "store.json"
    frame = pd.DataFrame({"m": [pd.Timestamp("2027-01-01 09:30"), pd.NaT], "n": [1, 2]})
    io.write_json(frame, _details(path))
    first = path.read_bytes()
    io.write_json(io.read_json(_details(path)), _details(path))
    assert path.read_bytes() == first


@pytest.mark.parametrize(
    ("declared", "value", "text"),
    [
        ("datetime", pd.Timestamp("2027-01-01 09:30"), "2027-01-01T09:30:00"),
        ("date", pd.Timestamp("2027-01-01"), "2027-01-01"),
    ],
)
def test_declared_date_column_is_read_as_dates(tmp_path, declared, value, text):
    path = tmp_path / "store.json"
    frame = pd.DataFrame({"key": ["a"], "m": pd.Series([value], dtype=object)})
    io.write_json(frame, _details(path, dtypes={"m": declared}))
    assert _strict_load(path) == [{"key": "a", "m": text}]
    data = CustomDataFrame.from_flow({
        "dtypes": {"m": declared},
        "input": _details(path, index="key"),
    })
    loaded = data.get_cell("a", "m")
    assert loaded == value
    assert isinstance(loaded, datetime.datetime)


@pytest.mark.parametrize(
    "value",
    [
        pd.Timedelta("1D"),
        object(),
        {1, 2},
        float("inf"),
        np.float64("-inf"),
        [object()],
        {datetime.date(2027, 1, 1): 1},
    ],
    ids=["timedelta", "object", "set", "inf", "-inf", "in-list", "date-key"],
)
def test_other_values_are_refused_by_column(tmp_path, value):
    path = tmp_path / "store.json"
    io.write_json(pd.DataFrame({"m": ["old"]}), _details(path))
    before = path.read_bytes()
    frame = pd.DataFrame({"fine": [1], "m": pd.Series([value], dtype=object)})
    with pytest.raises((TypeError, ValueError), match='column "m"'):
        io.write_json(frame, _details(path))
    assert path.read_bytes() == before


def test_callers_data_is_not_changed(tmp_path):
    inner = {"when": [datetime.date(2027, 1, 1)]}
    data = [{"m": inner}]
    io.write_json_file(data, str(tmp_path / "store.json"))
    assert data[0]["m"] is inner
    assert inner == {"when": [datetime.date(2027, 1, 1)]}

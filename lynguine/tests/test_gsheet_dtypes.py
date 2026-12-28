"""Google Sheets columns are read with their declared types, and can be written back.

Backlog: 2026-12-27_gsheet-ignores-dtypes.
"""

import datetime

import pandas as pd
import pytest

import lynguine.access.io as io
from lynguine.util.dtypes import DeclaredTypeError

DETAILS = {"filename": "sheet", "directory": ".", "sheet": "Tab", "header": 0}
# Google Sheets gives every cell as text, blanks as "", and booleans in capitals.
SHEET = {
    "n": ["1", ""],
    "x": ["1.5", ""],
    "ok": ["TRUE", "FALSE"],
    "seen": ["", "TRUE"],
    "day": ["2026-12-28", ""],
    "name": ["", "7"],
    "other": ["3", ""],
}
DTYPES = {"n": "int", "x": "float", "ok": "bool", "seen": "bool", "day": "date", "name": "str"}


@pytest.fixture
def sheet(monkeypatch):
    """Stand in for the sheet. Writing fills blanks as gspread_pandas does."""

    class Spread:
        written = None
        cells = pd.DataFrame(SHEET)

        def __init__(self, **kwargs):
            pass

        def sheet_to_df(self, **kwargs):
            return Spread.cells.copy()

        def df_to_sheet(self, df, **kwargs):
            Spread.written = df.fillna("").values.tolist()

    class Gspd:
        pass

    Gspd.Spread = Spread
    monkeypatch.setattr(io, "gspd", Gspd, raising=False)
    monkeypatch.setattr(io, "_require_gspread", lambda: None)
    monkeypatch.setattr(io, "_get_google_sheets_config", lambda details: {})
    return Spread


def test_declared_types_are_applied(sheet):
    df = io.read_gsheet({**DETAILS, "dtypes": DTYPES})
    assert df["n"].dtype == "Int64" and df["n"][0] == 1
    assert df["x"].dtype == "float64" and df["x"][0] == 1.5
    assert df["ok"].dtype == "boolean" and df["ok"].tolist() == [True, False]
    assert df["day"][0] == datetime.datetime(2026, 12, 28)
    assert df["name"].tolist() == [None, "7"]
    assert all(pd.isna(df[column][1]) for column in ("n", "x", "day"))
    assert pd.isna(df["seen"][0]) and df["seen"][1]


def test_undeclared_columns_are_unchanged(sheet):
    assert io.read_gsheet({**DETAILS, "dtypes": DTYPES})["other"].tolist() == ["3", ""]
    untyped = io.read_gsheet(DETAILS)
    assert {column: untyped[column].tolist() for column in untyped} == SHEET


def test_list_form_is_applied(sheet):
    declared = [{"field": "n", "type": "int_type"}, {"field": "absent", "type": "str_type"}]
    df = io.read_gsheet({**DETAILS, "dtypes": declared})
    assert df["n"].dtype == "Int64"
    assert "absent" not in df.columns


def test_a_cell_of_the_wrong_type_is_an_error(sheet):
    with pytest.raises(DeclaredTypeError, match="source sheet, row 1, column name: expected int, got 'x'"):
        sheet.cells = pd.DataFrame({"name": ["1", "x"]})
        io.read_gsheet({**DETAILS, "dtypes": {"name": "int"}})


def test_typed_columns_with_blanks_can_be_written_back(sheet):
    df = io.read_gsheet({**DETAILS, "dtypes": DTYPES})
    before = df.copy()
    io.write_gsheet(df, DETAILS)
    first, second = [dict(zip(SHEET, row)) for row in sheet.written]
    assert (first["n"], first["x"], first["seen"], first["name"]) == (1, 1.5, "", "")
    assert (second["n"], second["x"], second["seen"], second["day"]) == ("", "", True, "")
    assert str(first["day"]) == "2026-12-28 00:00:00"
    pd.testing.assert_frame_equal(df, before)

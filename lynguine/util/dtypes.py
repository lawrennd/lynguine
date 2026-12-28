"""Declared column dtypes (CIP-0024).

Logical types are a closed vocabulary. Undeclared columns keep the
CIP-0023 default: object dtype with ``None`` for missing.
"""

from __future__ import annotations

import datetime
import json
from collections.abc import Mapping

import numpy as np
import pandas as pd

from .dataframe import is_missing_store_value

LOGICAL_TYPES = (
    "any",
    "str",
    "int",
    "float",
    "bool",
    "date",
    "datetime",
    "structured",
)

PARQUET_LIST_TO_LOGICAL = {
    "str_type": "str",
    "int_type": "int",
    "float_type": "float",
    "bool_type": "bool",
}

LOGICAL_TO_PARQUET_LIST = {value: key for key, value in PARQUET_LIST_TO_LOGICAL.items()}


class DeclaredTypeError(TypeError):
    """Raised when a value does not match a declared column type."""


def _error(column, expected, value, *, source=None, row=None):
    where = []
    if source:
        where.append(f"source {source}")
    if row is not None:
        where.append(f"row {row!r}")
    where.append(f"column {column}")
    prefix = ", ".join(where)
    raise DeclaredTypeError(
        f"{prefix}: expected {expected}, got {value!r}"
    )


def normalise_logical_type(name: str) -> str:
    """Return a canonical logical type name or raise ValueError."""
    if not isinstance(name, str):
        raise ValueError(f"Declared dtype must be a string, got {type(name).__name__}.")
    key = name.strip()
    if key in PARQUET_LIST_TO_LOGICAL:
        return PARQUET_LIST_TO_LOGICAL[key]
    if key not in LOGICAL_TYPES:
        raise ValueError(
            f'Unknown dtype "{name}"; expected one of {list(LOGICAL_TYPES)} '
            f"or parquet list names {sorted(PARQUET_LIST_TO_LOGICAL)}."
        )
    return key


def parse_dtypes_declaration(declaration, *, source="interface") -> dict[str, str]:
    """Parse Interface ``dtypes:`` mapping or parquet ``[{field, type}]`` list."""
    if declaration is None:
        return {}
    parsed: dict[str, str] = {}
    if isinstance(declaration, Mapping):
        items = declaration.items()
    elif isinstance(declaration, list):
        items = []
        for entry in declaration:
            if not isinstance(entry, Mapping) or "field" not in entry or "type" not in entry:
                raise ValueError(
                    f'{source} dtypes list entries must include "field" and "type".'
                )
            items.append((entry["field"], entry["type"]))
    else:
        raise ValueError(
            f"{source} dtypes must be a mapping of column to type, "
            "or a list of {{field, type}} entries."
        )
    for column, logical in items:
        parsed[str(column)] = normalise_logical_type(str(logical))
    return parsed


def collect_interface_dtypes(interface) -> dict[str, str]:
    """Collect top-level ``dtypes:`` plus compute-entry ``dtype:`` declarations."""
    if interface is None:
        return {}
    declared = parse_dtypes_declaration(interface.get("dtypes") if hasattr(interface, "get") else None)
    compute = interface.get("compute") if hasattr(interface, "get") else None
    if isinstance(compute, list):
        for entry in compute:
            if isinstance(entry, Mapping) and "dtype" in entry and "field" in entry:
                field = str(entry["field"])
                logical = normalise_logical_type(str(entry["dtype"]))
                if field in declared and declared[field] != logical:
                    raise ValueError(
                        f'Column "{field}" is declared as {declared[field]} in dtypes '
                        f"and as {logical} on compute."
                    )
                declared[field] = logical
    return declared


def merge_dtype_maps(*maps) -> dict[str, str]:
    """Merge declared dtype maps; conflicting types raise."""
    merged: dict[str, str] = {}
    for mapping in maps:
        for column, logical in (mapping or {}).items():
            if column in merged and merged[column] != logical and "any" not in (merged[column], logical):
                raise ValueError(
                    f'Column "{column}" has conflicting declared types '
                    f"{merged[column]} and {logical}."
                )
            if column not in merged or merged[column] == "any":
                merged[column] = logical
    return merged


def _as_bool(value, column, source, row):
    if isinstance(value, bool):
        return value
    if value in (0, 1, 0.0, 1.0):
        return bool(value)
    if isinstance(value, str) and value.strip() in {"0", "1", "true", "false", "True", "False"}:
        return value.strip().lower() in {"1", "true"}
    _error(column, "bool", value, source=source, row=row)


def _as_int(value, column, source, row):
    if isinstance(value, bool):
        _error(column, "int", value, source=source, row=row)
    if isinstance(value, (int, np.integer)) and not isinstance(value, (bool, np.bool_)):
        return int(value)
    if isinstance(value, (float, np.floating)) and float(value).is_integer():
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        try:
            number = float(text)
        except ValueError:
            _error(column, "int", value, source=source, row=row)
        if number.is_integer():
            return int(number)
    _error(column, "int", value, source=source, row=row)


def _as_float(value, column, source, row):
    if isinstance(value, bool):
        _error(column, "float", value, source=source, row=row)
    if isinstance(value, (int, float, np.integer, np.floating)) and not isinstance(value, (bool, np.bool_)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            _error(column, "float", value, source=source, row=row)
    _error(column, "float", value, source=source, row=row)


def _as_datetime(value, column, source, row, *, date_only=False):
    if isinstance(value, pd.Timestamp):
        parsed = value.to_pydatetime()
    elif isinstance(value, datetime.datetime):
        parsed = value
    elif isinstance(value, datetime.date):
        parsed = datetime.datetime(value.year, value.month, value.day)
    elif isinstance(value, str):
        text = value.strip()
        try:
            parsed = datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            try:
                parsed = datetime.datetime.strptime(text[:10], "%Y-%m-%d")
            except ValueError:
                _error(column, "date" if date_only else "datetime", value, source=source, row=row)
    else:
        _error(column, "date" if date_only else "datetime", value, source=source, row=row)
    if date_only:
        return datetime.datetime(parsed.year, parsed.month, parsed.day)
    return parsed


def _as_structured(value, column, source, row):
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            _error(column, "structured", value, source=source, row=row)
        if isinstance(parsed, (dict, list)):
            return parsed
    _error(column, "structured", value, source=source, row=row)


def cast_value(value, logical, *, column, source=None, row=None, for_write=False):
    """Cast one cell to a logical type. Missing becomes the store marker."""
    logical = normalise_logical_type(logical)
    if logical == "any":
        return None if is_missing_store_value(value) else value
    if is_missing_store_value(value):
        if logical == "int":
            return pd.NA
        if logical == "bool":
            return pd.NA
        if logical in {"date", "datetime"}:
            return pd.NaT
        if logical == "float":
            return float("nan")
        return None
    if logical == "str":
        if for_write and not isinstance(value, str):
            _error(column, "str", value, source=source, row=row)
        return value if isinstance(value, str) else str(value)
    if logical == "int":
        return _as_int(value, column, source, row)
    if logical == "float":
        if for_write and isinstance(value, bool):
            _error(column, "float", value, source=source, row=row)
        return _as_float(value, column, source, row)
    if logical == "bool":
        return _as_bool(value, column, source, row)
    if logical == "date":
        return _as_datetime(value, column, source, row, date_only=True)
    if logical == "datetime":
        return _as_datetime(value, column, source, row, date_only=False)
    if logical == "structured":
        return _as_structured(value, column, source, row)
    return value


def apply_declared_dtypes(df, declared, *, source=None):
    """Cast declared columns on a frame. Undeclared columns stay as-is."""
    if df is None or not declared:
        return df
    if isinstance(df, pd.Series):
        out = df.copy()
        for column, logical in declared.items():
            if column in out.index:
                out.at[column] = cast_value(
                    out.at[column], logical, column=column, source=source, row=out.name
                )
        return out
    if not isinstance(df, pd.DataFrame):
        return df
    out = df.copy()
    for column, logical in declared.items():
        if column not in out.columns:
            continue
        values = []
        for row, value in out[column].items():
            values.append(cast_value(value, logical, column=column, source=source, row=row))
        if logical == "int":
            out[column] = pd.Series(values, index=out.index, dtype="Int64")
        elif logical == "bool":
            out[column] = pd.Series(values, index=out.index, dtype="boolean")
        elif logical == "float":
            out[column] = pd.Series(values, index=out.index, dtype="float64")
        elif logical in {"date", "datetime"}:
            out[column] = pd.to_datetime(pd.Series(values, index=out.index))
        else:
            out[column] = pd.Series(values, index=out.index, dtype=object)
    return out


def view_missing(value, logical=None):
    """Return ``None`` for a missing typed cell; leave undeclared values unchanged."""
    if logical and logical != "any" and is_missing_store_value(value):
        return None
    return value


def coerce_write_value(value, logical, *, column, row=None):
    """Validate a write against a declared type. Lossless conversions allowed."""
    if not logical or logical == "any":
        return value
    if logical == "float" and isinstance(value, int) and not isinstance(value, bool):
        return float(value)
    return cast_value(value, logical, column=column, row=row, for_write=True)


def parquet_list_from_declared(declared: Mapping[str, str]) -> list[dict[str, str]]:
    """Convert a logical mapping into the existing parquet dtypes list form."""
    entries = []
    for column, logical in declared.items():
        parquet_name = LOGICAL_TO_PARQUET_LIST.get(logical)
        if parquet_name:
            entries.append({"field": column, "type": parquet_name})
    return entries


def propose_dtypes(df) -> dict[str, str]:
    """Draft a ``dtypes:`` mapping from a loaded store for the user to review."""
    if isinstance(df, pd.Series):
        frame = df.to_frame().T
    else:
        frame = df
    proposed = {}
    for column in frame.columns:
        series = frame[column]
        values = [value for value in series.tolist() if not is_missing_store_value(value)]
        if not values:
            proposed[str(column)] = "any"
            continue
        if all(isinstance(value, (bool, np.bool_)) for value in values):
            proposed[str(column)] = "bool"
        elif all(isinstance(value, (int, np.integer)) and not isinstance(value, (bool, np.bool_)) for value in values):
            proposed[str(column)] = "int"
        elif all(isinstance(value, (int, float, np.integer, np.floating)) and not isinstance(value, (bool, np.bool_)) for value in values):
            proposed[str(column)] = "float"
        elif all(isinstance(value, (datetime.datetime, datetime.date, pd.Timestamp)) for value in values):
            proposed[str(column)] = "datetime"
        elif all(isinstance(value, (dict, list)) for value in values):
            proposed[str(column)] = "structured"
        elif all(isinstance(value, str) for value in values):
            proposed[str(column)] = "str"
        else:
            proposed[str(column)] = "any"
    return proposed


def yaml_ready_value(value, logical=None):
    """Convert a store cell into a YAML scalar / null / structured value."""
    if is_missing_store_value(value):
        return None
    if logical in {"date", "datetime"} and isinstance(value, (datetime.datetime, datetime.date, pd.Timestamp)):
        if logical == "date":
            if isinstance(value, pd.Timestamp):
                return value.date().isoformat()
            if isinstance(value, datetime.datetime):
                return value.date().isoformat()
            return value.isoformat()
        if isinstance(value, pd.Timestamp):
            return value.isoformat()
        return value.isoformat()
    if logical == "int" and not isinstance(value, bool):
        return int(value)
    if logical == "float":
        return float(value)
    if logical == "bool":
        return bool(value)
    return value

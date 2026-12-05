"""CIP-001D: bulk nested conversion matches the original per-element one."""

import math

import numpy as np
import pandas as pd
import pytest

import lynguine.access.io as io


def _reference_cell_from_arrow(value):
    """Frozen copy of the pre-CIP-001D per-element conversion."""
    if value is None:
        return None
    if isinstance(value, np.ndarray):
        return [_reference_cell_from_arrow(item) for item in value.tolist()]
    if isinstance(value, (list, tuple)):
        return [_reference_cell_from_arrow(item) for item in value]
    if isinstance(value, (np.floating, float)):
        return float(value)
    if isinstance(value, (np.integer,)):
        return int(value)
    return value


def _identical(a, b):
    """Equality that also checks Python types and treats NaN as equal."""
    if type(a) is not type(b):
        return False
    if isinstance(a, float):
        return (math.isnan(a) and math.isnan(b)) or a == b
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(_identical(x, y) for x, y in zip(a, b))
    return a == b


def _obj(*items):
    arr = np.empty(len(items), dtype=object)
    for i, item in enumerate(items):
        arr[i] = item
    return arr


CASES = {
    "float64_vector": np.array([0.5, -1.25, 3.0]),
    "float32_vector": np.array([0.1, 0.2, 0.3], dtype="float32"),
    "float16_vector": np.array([0.1, 0.2], dtype="float16"),
    "int64_vector": np.array([1, 2, 3]),
    "int8_vector": np.array([1, -2, 3], dtype="int8"),
    "uint64_vector": np.array([1, 2**63], dtype="uint64"),
    "bool_vector": np.array([True, False]),
    "string_vector": np.array(["a", "bc"]),
    "empty_float": np.array([], dtype="float64"),
    "nan_and_inf": np.array([np.nan, np.inf, -np.inf, 0.0]),
    "matrix_2d": np.arange(6, dtype="float64").reshape(2, 3),
    "object_of_float_vectors": _obj(np.array([1.0, 2.0]), np.array([3.0, 4.0])),
    "object_ragged": _obj(np.array([1.0]), np.array([2.0, 3.0, 4.0])),
    "object_with_none": _obj(np.array([1.0, 2.0]), None, np.array([3.0])),
    "object_with_empty": _obj(np.array([], dtype="float64"), np.array([1.0])),
    "object_of_strings": _obj("a", None, "c"),
    "object_with_numpy_scalars": _obj(np.float64(1.5), np.int64(2), "x", None),
    "object_nested_object": _obj(_obj(np.array([1.0]), None), _obj()),
    "python_list_of_arrays": [np.array([1.0, 2.0]), np.array([3.0])],
    "python_tuple": (np.array([1.0]), 2, None, "s"),
    "none_cell": None,
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_cell_conversion_identical_to_reference(name):
    value = CASES[name]
    got = io._cell_from_arrow(value)
    expected = _reference_cell_from_arrow(value)
    assert _identical(got, expected), (got, expected)


@pytest.mark.parametrize("name", sorted(CASES))
def test_no_numpy_types_leak(name):
    def walk(x):
        if isinstance(x, (list, tuple)):
            for item in x:
                walk(item)
        else:
            assert not isinstance(x, (np.generic, np.ndarray)), type(x)

    walk(io._cell_from_arrow(CASES[name]))


def test_python_lists_from_parquet_matches_reference_on_dataframe():
    df = pd.DataFrame(
        {
            "name": ["corpus", "other"],
            "emb": [
                _obj(np.array([1.0, 2.0]), np.array([3.0, 4.0])),
                _obj(np.array([5.0, 6.0]), None),
            ],
            "ids": [np.array(["a", "b"], dtype=object), None],
            "scalar": [1, 2],
        }
    )
    out = io._python_lists_from_parquet(df)
    for col in ("emb", "ids"):
        expected = [_reference_cell_from_arrow(v) for v in df[col].tolist()]
        assert _identical(list(out[col]), expected), col
    assert list(out["name"]) == ["corpus", "other"]
    assert list(out["scalar"]) == [1, 2]


def test_parquet_round_trip_values_unchanged(tmp_path):
    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    table = pa.table(
        {
            "Name": ["corpus"],
            "phrases": [["one", "two", "three"]],
            "embeddings": [[[0.1, 0.2], [0.3, 0.4], [0.5, 0.6]]],
            "counts": [[1, 2, 3]],
            "maybe": [[1.5, None, 2.5]],
        }
    )
    path = tmp_path / "pack.parquet"
    pq.write_table(table, path)
    df = io.read_parquet({"directory": str(tmp_path), "filename": "pack.parquet", "index": "Name"})
    raw = pq.read_table(path).to_pandas()
    for col in ("phrases", "embeddings", "counts", "maybe"):
        expected = [_reference_cell_from_arrow(v) for v in raw[col].tolist()]
        assert _identical(list(df[col]), expected), col
    assert df["embeddings"].iloc[0] == [[0.1, 0.2], [0.3, 0.4], [0.5, 0.6]]
    assert all(type(x) is float for row in df["embeddings"].iloc[0] for x in row)

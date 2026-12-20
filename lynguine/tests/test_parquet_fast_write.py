"""Fast numeric-list write path for parquet stores (CIP-0015 follow-up)."""

import numpy as np
import pandas as pd
import pytest

pa = pytest.importorskip("pyarrow")
pq = pytest.importorskip("pyarrow.parquet")

import lynguine.access.io as io
from lynguine.access.io import (
    _cell_as_nested_list,
    _dataframe_to_arrow_table,
    _numeric_list_column_to_arrow,
    _parquet_write_options,
    read_parquet,
    write_parquet,
)

DEPTH1 = pa.list_(pa.float32())
DEPTH2 = pa.list_(pa.list_(pa.float32()))


def _reference(values, arrow_type):
    """The original per-element conversion."""
    return pa.array([_cell_as_nested_list(v) for v in values], type=arrow_type)


@pytest.mark.parametrize(
    "values",
    [
        [[0.1, 0.2], [0.3, 0.4]],
        [np.array([0.5, 1.5], dtype=np.float32), np.array([2.0, 3.0])],
        [[1, 2, 3], [4, 5]],  # ints, ragged across cells
        [[0.1, 0.2], None, [], [0.3]],
        [None, None],
        [float("nan"), [0.1]],  # missing cell as NaN float
        [],
    ],
)
def test_depth1_matches_reference(values):
    fast = _numeric_list_column_to_arrow(values, 1, pa)
    assert fast is not None
    assert fast.type == DEPTH1
    assert fast.equals(_reference(values, DEPTH1))


@pytest.mark.parametrize(
    "values",
    [
        [[[0.1, 0.2], [0.3, 0.4]], [[0.5, 0.6]]],
        [np.arange(6, dtype=np.float32).reshape(3, 2)],
        [[[0.1], [0.2, 0.3], []], None, [], [[1, 2]]],  # ragged rows, empties
        [[np.array([1.0, 2.0]), np.array([3.0])]],  # list of arrays, ragged
        [None],
        [[]],
    ],
)
def test_depth2_matches_reference(values):
    fast = _numeric_list_column_to_arrow(values, 2, pa)
    assert fast is not None
    assert fast.type == DEPTH2
    assert fast.equals(_reference(values, DEPTH2))


@pytest.mark.parametrize(
    "values, depth",
    [
        ([[0.1, float("nan")]], 1),  # NaN element becomes null on the slow path
        ([[[0.1, float("nan")]]], 2),
        ([[0.1, None]], 1),
        ([["a", "b"]], 1),  # not numeric
        ([[True, False]], 1),
        ([[[0.1, 0.2]]], 1),  # nesting deeper than declared
        ([[0.1, 0.2]], 2),  # shallower than declared
        ([0.5], 1),  # scalar cell
    ],
)
def test_unqualified_cells_decline_the_fast_path(values, depth):
    assert _numeric_list_column_to_arrow(values, depth, pa) is None


def test_nan_elements_still_written_as_nulls():
    frame = pd.DataFrame({"e": [[0.1, float("nan")], [0.2, 0.3]]})
    table = _dataframe_to_arrow_table(frame, {}, pa)
    first, second = table.column("e").to_pylist()
    assert first[0] == pytest.approx(0.1) and first[1] is None
    assert second == pytest.approx([0.2, 0.3])


def test_regular_block_never_calls_the_per_element_converter(monkeypatch):
    def boom(_):
        raise AssertionError("per-element conversion used on a regular block")

    monkeypatch.setattr(io, "_cell_as_nested_list", boom)
    rng = np.random.default_rng(0)
    frame = pd.DataFrame(
        {
            "pack": [rng.random((50, 16)).tolist()],
            "vec": [rng.random(16).tolist()],
        }
    )
    table = _dataframe_to_arrow_table(frame, {}, pa)
    assert table.schema.field("pack").type == DEPTH2
    assert table.schema.field("vec").type == DEPTH1


def test_corpus_shaped_round_trip(tmp_path):
    rng = np.random.default_rng(1)
    block = rng.random((300, 32), dtype=np.float32)
    frame = pd.DataFrame(
        {
            "embeddings": [block.tolist()],
            "phrases": [[f"p{i}" for i in range(300)]],
        },
        index=pd.Index(["corpus"], name="index"),
    )
    details = {"type": "parquet", "filename": "pack.parquet", "directory": str(tmp_path)}
    write_parquet(frame, details)
    back = read_parquet(details)
    got = np.asarray(back["embeddings"].iloc[0], dtype=np.float32)
    assert got.shape == block.shape
    np.testing.assert_array_equal(got, block)
    assert back["phrases"].iloc[0] == frame["phrases"].iloc[0]


def test_write_options_disable_dictionary_for_vectors_only():
    table = pa.table(
        {
            "e": pa.array([[0.1, 0.2]], type=DEPTH1),
            "p": pa.array([[[0.1]]], type=DEPTH2),
            "s": pa.array(["x"]),
        }
    )
    options = _parquet_write_options(table, pa)
    assert options == {"use_dictionary": ["s"], "write_statistics": ["s"]}


def test_write_options_empty_without_vectors():
    assert _parquet_write_options(pa.table({"s": ["x"]}), pa) == {}


def test_written_vector_columns_are_plain_encoded(tmp_path):
    frame = pd.DataFrame({"e": [[0.1, 0.2], [0.3, 0.4]], "s": ["a", "a"]})
    details = {"type": "parquet", "filename": "t.parquet", "directory": str(tmp_path)}
    write_parquet(frame, details)
    meta = pq.ParquetFile(str(tmp_path / "t.parquet")).metadata.row_group(0)
    encodings = {
        meta.column(i).path_in_schema: set(meta.column(i).encodings)
        for i in range(meta.num_columns)
    }
    vector = next(v for k, v in encodings.items() if k.startswith("e."))
    assert not {"PLAIN_DICTIONARY", "RLE_DICTIONARY"} & vector
    string = encodings["s"]
    assert {"PLAIN_DICTIONARY", "RLE_DICTIONARY"} & string

"""CIP-001D: ``select_columns`` narrows the parquet read without changing results."""

import copy

import pandas as pd
import pytest

pa = pytest.importorskip("pyarrow")
pq = pytest.importorskip("pyarrow.parquet")

import lynguine.access.io as io


def _write_pack(tmp_path):
    table = pa.table(
        {
            "Name": ["a", "b"],
            "title": ["T1", "T2"],
            "score": [1.5, 2.5],
            "embeddings": [[[0.1, 0.2], [0.3, 0.4]], [[0.5, 0.6], [0.7, 0.8]]],
            "extra": [[1, 2], [3, 4]],
        }
    )
    pq.write_table(table, tmp_path / "pack.parquet")
    return {
        "type": "parquet",
        "directory": str(tmp_path),
        "filename": "pack.parquet",
    }


@pytest.fixture
def pack(tmp_path):
    return _write_pack(tmp_path)


@pytest.fixture
def requested(monkeypatch):
    """Record the ``columns`` argument passed to ``pq.read_table``."""
    calls = []
    real = pq.read_table

    def spy(*args, **kwargs):
        calls.append(kwargs.get("columns"))
        return real(*args, **kwargs)

    monkeypatch.setattr(pq, "read_table", spy)
    return calls


def _read(details):
    df, _ = io.read_data(copy.deepcopy(details))
    return df


def test_no_select_reads_everything(pack, requested):
    df = _read(pack)
    assert requested == [None]
    assert set(df.columns) == {"Name", "title", "score", "embeddings", "extra"}


def test_select_reads_only_selected(pack, requested):
    df = _read({**pack, "select_columns": ["Name", "score"]})
    assert requested == [["Name", "score"]]
    assert list(df.columns) == ["Name", "score"]


def test_projected_result_equals_full_read_then_select(pack):
    select = ["score", "title", "embeddings"]
    full = _read(pack).loc[:, select]
    narrow = _read({**pack, "select_columns": select})
    pd.testing.assert_frame_equal(full, narrow)
    assert narrow["embeddings"].iloc[0] == [[0.1, 0.2], [0.3, 0.4]]


def test_select_order_is_respected(pack):
    df = _read({**pack, "select_columns": ["score", "Name"]})
    assert list(df.columns) == ["score", "Name"]


def test_rename_then_select_uses_new_names(pack, requested):
    df = _read(
        {
            **pack,
            "rename_columns": {"title": "heading"},
            "select_columns": ["Name", "heading"],
        }
    )
    assert list(df.columns) == ["Name", "heading"]
    assert df["heading"].tolist() == ["T1", "T2"]
    assert "embeddings" not in requested[0]


def test_missing_rename_key_still_raises(pack):
    with pytest.raises(ValueError, match="rename_columns"):
        _read(
            {
                **pack,
                "rename_columns": {"nope": "x"},
                "select_columns": ["Name"],
            }
        )


def test_missing_ignore_key_still_raises(pack):
    with pytest.raises(ValueError, match="ignore_columns"):
        _read({**pack, "ignore_columns": ["nope"], "select_columns": ["Name"]})


def test_ignored_column_present_is_dropped(pack):
    df = _read(
        {**pack, "ignore_columns": ["title"], "select_columns": ["Name", "score"]}
    )
    assert list(df.columns) == ["Name", "score"]


def test_add_columns_in_select_not_in_file(pack, requested):
    df = _read(
        {
            **pack,
            "add_columns": ["notes"],
            "select_columns": ["Name", "notes"],
        }
    )
    assert requested == [["Name"]]
    assert list(df.columns) == ["Name", "notes"]
    assert df["notes"].isna().all() or all(v is None for v in df["notes"])


def test_missing_selected_column_still_raises_keyerror(pack):
    with pytest.raises(KeyError):
        _read({**pack, "select_columns": ["Name", "does_not_exist"]})


def test_only_added_columns_falls_back_to_full_read(pack, requested):
    df = _read({**pack, "add_columns": ["notes"], "select_columns": ["notes"]})
    assert requested == [None]
    assert list(df.columns) == ["notes"]


def test_empty_select_falls_back_to_full_read(pack, requested):
    _read({**pack, "select_columns": []})
    assert requested == [None]


def test_selecting_every_column_is_a_full_read(pack, requested):
    _read({**pack, "select_columns": ["Name", "title", "score", "embeddings", "extra"]})
    assert requested == [None]


def test_pandas_named_index_is_restored(tmp_path, requested):
    frame = pd.DataFrame(
        {"score": [1.0, 2.0], "title": ["x", "y"], "big": [[1.0], [2.0]]},
        index=pd.Index(["a", "b"], name="Name"),
    )
    frame.to_parquet(tmp_path / "idx.parquet")
    details = {
        "type": "parquet",
        "directory": str(tmp_path),
        "filename": "idx.parquet",
    }
    full = _read(details)
    narrow = _read({**details, "select_columns": ["score"]})
    assert requested[-1] is not None and "big" not in requested[-1]
    assert narrow.index.name == full.index.name == "Name"
    assert narrow.index.tolist() == full.index.tolist()
    pd.testing.assert_frame_equal(full.loc[:, ["score"]], narrow)

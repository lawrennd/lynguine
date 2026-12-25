"""CIP-0033: ``projection: partial`` in finalize_data and the parquet/CSV readers."""

import numpy as np
import pandas as pd
import pytest
import yaml

import lynguine.access.io as io


ROWS = [
    {"Name": "a", "title": "Alpha", "score": 1.0, "wide": "x" * 50},
    {"Name": "b", "title": "Beta", "score": 2.0, "wide": "y" * 50},
]


@pytest.fixture
def pq():
    pytest.importorskip("pyarrow")
    import pyarrow.parquet as pq

    return pq


def _yaml(tmp_path, rows=ROWS, filename="store.yml", **extra):
    (tmp_path / filename).write_text(yaml.safe_dump(rows), encoding="utf-8")
    return {"type": "yaml", "directory": str(tmp_path), "filename": filename, "index": "Name", **extra}


def _parquet(tmp_path, rows=ROWS, filename="store.parquet", write_index=False, **extra):
    frame = pd.DataFrame(rows)
    if write_index:
        frame = frame.set_index("Name")
    frame.to_parquet(tmp_path / filename, index=write_index)
    return {"type": "parquet", "directory": str(tmp_path), "filename": filename, "index": "Name", **extra}


def _csv(tmp_path, rows=ROWS, filename="store.csv", **extra):
    pd.DataFrame(rows).to_csv(tmp_path / filename, index=False)
    return {"type": "csv", "directory": str(tmp_path), "filename": filename, "index": "Name", **extra}


def _read(details):
    df, _ = io.read_data(details)
    if "Name" in df.columns:
        df = df.set_index("Name")
    return df


def _restricted(full, names):
    """Full frame restricted to the present names, in select order."""
    return full.loc[:, [name for name in names if name in full.columns]]


# --- Validation -------------------------------------------------------------


def test_unknown_projection_value_raises(tmp_path):
    with pytest.raises(ValueError, match='Unknown projection .*"partial"'):
        io.read_data(_yaml(tmp_path, projection="lazy", select_columns=["title"]))


@pytest.mark.parametrize("names", ["title", [1, 2], [["title"]]])
def test_malformed_names_under_partial_raise(tmp_path, names):
    with pytest.raises(ValueError, match="must be a list of column names"):
        io.read_data(_yaml(tmp_path, projection="partial", select_columns=names))


def test_projection_without_a_list_reads_everything(tmp_path):
    full = _read(_yaml(tmp_path))
    pd.testing.assert_frame_equal(_read(_yaml(tmp_path, projection="partial")), full)


# --- Default behaviour unchanged --------------------------------------------


def test_without_partial_absent_select_name_still_raises(tmp_path):
    with pytest.raises(KeyError):
        io.read_data(_yaml(tmp_path, select_columns=["Name", "nope"]))


def test_without_partial_absent_ignore_name_still_raises(tmp_path):
    with pytest.raises(ValueError, match='ignore_columns contains key "nope"'):
        io.read_data(_yaml(tmp_path, ignore_columns=["nope"]))


def test_without_partial_csv_reads_every_column(tmp_path, mocker):
    spy = mocker.spy(io.pd, "read_csv")
    io.read_data(_csv(tmp_path))
    assert "usecols" not in spy.call_args.kwargs


# --- Ledger ------------------------------------------------------------------


def test_ledger_is_shared_by_copies():
    import copy

    ledger = io._ProjectionLedger()
    assert copy.copy(ledger) is ledger
    assert copy.deepcopy({"leaf": ledger})["leaf"] is ledger


def test_ledger_reaches_partial_leaves_only():
    ledger = io._ProjectionLedger()
    spec = {
        "type": "hstack",
        "specifications": [
            {"type": "yaml", "projection": "partial"},
            {"type": "yaml"},
            "not-a-spec",
        ],
    }
    out = io._with_projection_ledger(spec, ledger)
    first, second, third = out["specifications"]
    assert first["_projection_ledger"] is ledger
    assert "_projection_ledger" not in second
    assert third == "not-a-spec"
    assert "_projection_ledger" not in spec["specifications"][0]


# --- finalize_data (document-like formats narrow after the read) -----------


def test_yaml_select_tolerates_absent_names_and_keeps_index(tmp_path):
    full = _read(_yaml(tmp_path))
    df = _read(_yaml(tmp_path, projection="partial", select_columns=["score", "elsewhere"]))
    pd.testing.assert_frame_equal(df, _restricted(full, {"score"}))


def test_yaml_ignore_tolerates_absent_names(tmp_path):
    full = _read(_yaml(tmp_path))
    df = _read(_yaml(tmp_path, projection="partial", ignore_columns=["wide", "elsewhere"]))
    pd.testing.assert_frame_equal(df, full.drop(columns=["wide"]))


def test_ignore_never_drops_the_index(tmp_path):
    df = _read(_yaml(tmp_path, projection="partial", ignore_columns=["Name", "wide"]))
    assert df.index.name == "Name" and list(df.index) == ["a", "b"]
    assert "wide" not in df.columns


def test_select_after_rename(tmp_path):
    details = _yaml(
        tmp_path,
        projection="partial",
        rename_columns={"title": "heading"},
        select_columns=["heading", "elsewhere"],
    )
    df = _read(details)
    assert list(df.columns) == ["heading"]
    assert list(df["heading"]) == ["Alpha", "Beta"]


def test_rename_keys_stay_strict_under_partial(tmp_path):
    details = _yaml(
        tmp_path,
        projection="partial",
        rename_columns={"missing": "x"},
        select_columns=["title"],
    )
    with pytest.raises(ValueError, match='rename_columns contains key "missing"'):
        io.read_data(details)


def test_row_number_index_is_kept(tmp_path):
    details = _yaml(tmp_path, projection="partial", select_columns=["title"])
    details["index"] = {"type": "row_number"}
    df, _ = io.read_data(details)
    assert list(df.columns) == ["title", "row"]
    assert list(df["row"]) == [0, 1]


def test_yaml_directory_keeps_path_fields(tmp_path):
    (tmp_path / "a.yml").write_text("title: Alpha\nwide: x\n", encoding="utf-8")
    details = {
        "type": "yaml_directory",
        "index": "sourceFilename",
        "projection": "partial",
        "select_columns": ["title"],
        "source": [{"directory": str(tmp_path), "glob": "*.yml"}],
    }
    df, _ = io.read_data(details)
    assert set(df.columns) == {"title", "sourceRoot", "sourceDirectory", "sourceFilename"}


# --- Parquet -----------------------------------------------------------------


def test_parquet_select_reads_only_projected_columns(tmp_path, pq, mocker):
    full = _read(_parquet(tmp_path))
    spy = mocker.spy(pq, "read_table")
    df = _read(_parquet(tmp_path, projection="partial", select_columns=["title", "elsewhere"]))
    assert spy.call_args.kwargs["columns"] == ["Name", "title"]
    pd.testing.assert_frame_equal(df, _restricted(full, {"title"}))


def test_parquet_ignore_reads_schema_minus_exclusions(tmp_path, pq, mocker):
    full = _read(_parquet(tmp_path))
    spy = mocker.spy(pq, "read_table")
    df = _read(_parquet(tmp_path, projection="partial", ignore_columns=["wide", "elsewhere"]))
    assert spy.call_args.kwargs["columns"] == ["Name", "title", "score"]
    pd.testing.assert_frame_equal(df, full.drop(columns=["wide"]))


def test_parquet_pandas_index_restored(tmp_path, pq, mocker):
    full = _read(_parquet(tmp_path, write_index=True))
    spy = mocker.spy(pq, "read_table")
    df = _read(
        _parquet(tmp_path, write_index=True, projection="partial", select_columns=["score"])
    )
    assert set(spy.call_args.kwargs["columns"]) == {"Name", "score"}
    pd.testing.assert_frame_equal(df, _restricted(full, {"score"}))


def test_parquet_rename_key_is_read(tmp_path, pq, mocker):
    spy = mocker.spy(pq, "read_table")
    details = _parquet(
        tmp_path,
        projection="partial",
        rename_columns={"title": "heading"},
        select_columns=["heading"],
    )
    df = _read(details)
    assert set(spy.call_args.kwargs["columns"]) == {"Name", "title"}
    assert list(df.columns) == ["heading"]


def test_parquet_projection_of_nothing_keeps_rows(tmp_path, pq):
    df = _read(_parquet(tmp_path, projection="partial", select_columns=["elsewhere"]))
    assert list(df.index) == ["a", "b"] and df.columns.empty


def test_parquet_ignore_of_nothing_present_reads_everything(tmp_path, pq, mocker):
    spy = mocker.spy(pq, "read_table")
    _read(_parquet(tmp_path, projection="partial", ignore_columns=["elsewhere"]))
    assert "columns" not in spy.call_args.kwargs


# --- CSV -----------------------------------------------------------------------


def _usecols(spy, names):
    return [name for name in names if spy.call_args.kwargs["usecols"](name)]


def test_csv_select_passes_usecols(tmp_path, mocker):
    full = _read(_csv(tmp_path))
    spy = mocker.spy(io.pd, "read_csv")
    df = _read(_csv(tmp_path, projection="partial", select_columns=["score", "elsewhere"]))
    assert _usecols(spy, ["Name", "title", "score", "wide"]) == ["Name", "score"]
    pd.testing.assert_frame_equal(df, _restricted(full, {"score"}))


def test_csv_ignore_passes_usecols(tmp_path, mocker):
    full = _read(_csv(tmp_path))
    spy = mocker.spy(io.pd, "read_csv")
    df = _read(_csv(tmp_path, projection="partial", ignore_columns=["wide", "Name"]))
    assert _usecols(spy, ["Name", "title", "score", "wide"]) == ["Name", "title", "score"]
    pd.testing.assert_frame_equal(df, full.drop(columns=["wide"]))


def test_csv_with_dtypes_for_unread_columns(tmp_path):
    details = _csv(
        tmp_path,
        projection="partial",
        select_columns=["title"],
        dtypes=[
            {"field": "score", "type": "float_type"},
            {"field": "title", "type": "str_type"},
        ],
    )
    df = _read(details)
    assert list(df.columns) == ["title"]


# --- parquet_directory -------------------------------------------------------


def _codebook_tree(tmp_path):
    for name in ("k60", "k90"):
        directory = tmp_path / name
        directory.mkdir()
        pd.DataFrame(
            {
                "labels": [["a", "b"]],
                "centroids": [[np.zeros(3), np.ones(3)]],
                "vq_spec": ["x" * 100],
            }
        ).to_parquet(directory / "codebook.parquet", index=False)


def _directory(tmp_path, **extra):
    return {
        "type": "parquet_directory",
        "index": "sourceDirectory",
        "source": [{"directory": str(tmp_path), "glob": "*/codebook.parquet"}],
        **extra,
    }


def test_parquet_directory_select_narrows_each_file(tmp_path, pq, mocker):
    _codebook_tree(tmp_path)
    spy = mocker.spy(pq, "read_table")
    df, _ = io.read_data(
        _directory(tmp_path, projection="partial", select_columns=["labels", "elsewhere"])
    )
    assert [call.kwargs["columns"] for call in spy.call_args_list] == [["labels"], ["labels"]]
    assert set(df.columns) == {"labels", "sourceRoot", "sourceDirectory", "sourceFilename"}
    assert sorted(df["sourceDirectory"]) == ["k60", "k90"]


def test_parquet_directory_ignore_narrows_each_file(tmp_path, pq, mocker):
    _codebook_tree(tmp_path)
    spy = mocker.spy(pq, "read_table")
    df, _ = io.read_data(_directory(tmp_path, projection="partial", ignore_columns=["vq_spec"]))
    assert spy.call_args.kwargs["columns"] == ["labels", "centroids"]
    assert "vq_spec" not in df.columns
    assert isinstance(df["centroids"].iloc[0][0], np.ndarray)


def test_parquet_directory_intersects_source_columns(tmp_path, pq, mocker):
    _codebook_tree(tmp_path)
    details = _directory(tmp_path, projection="partial", select_columns=["labels"])
    details["source"][0]["columns"] = ["labels", "centroids"]
    spy = mocker.spy(pq, "read_table")
    io.read_data(details)
    assert spy.call_args.kwargs["columns"] == ["labels"]


def test_parquet_directory_source_columns_stay_strict(tmp_path, pq):
    _codebook_tree(tmp_path)
    details = _directory(tmp_path, projection="partial", select_columns=["labels"])
    details["source"][0]["columns"] = ["nope"]
    with pytest.raises(ValueError, match='has no column "nope"'):
        io.read_data(details)


def test_parquet_directory_without_partial_is_unchanged(tmp_path, pq, mocker):
    _codebook_tree(tmp_path)
    spy = mocker.spy(pq, "read_table")
    io.read_data(_directory(tmp_path))
    assert spy.call_args.kwargs["columns"] is None


# --- Equivalence across formats ----------------------------------------------


@pytest.mark.parametrize("writer", ["yaml", "csv", "parquet"])
@pytest.mark.parametrize(
    "projection",
    [
        {"select_columns": ["title", "score"]},
        {"select_columns": ["wide", "elsewhere"]},
        {"ignore_columns": ["wide"]},
        {"ignore_columns": ["title", "score", "elsewhere"]},
    ],
)
def test_projected_frame_equals_full_frame_restricted(tmp_path, writer, projection):
    if writer == "parquet":
        pytest.importorskip("pyarrow")
    make = {"yaml": _yaml, "csv": _csv, "parquet": _parquet}[writer]
    full = _read(make(tmp_path))
    df = _read(make(tmp_path, projection="partial", **projection))
    if "select_columns" in projection:
        expected = _restricted(full, projection["select_columns"])
    else:
        expected = full.drop(columns=[c for c in projection["ignore_columns"] if c in full.columns])
    pd.testing.assert_frame_equal(df, expected)

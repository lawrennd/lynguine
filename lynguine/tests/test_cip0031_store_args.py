"""CIP-0031: ``store_args`` reads columns of declared interface stores."""

import os

import pandas as pd
import pytest
import yaml

from lynguine.access.paths import PathEscapeError
from lynguine.assess.compute import Compute
from lynguine.config.interface import Interface


PHRASES = [
    {"phrase_id": "p1", "quote": "alpha", "format": "essay", "doc_id": "d1"},
    {"phrase_id": "p2", "quote": "beta", "format": "letter", "doc_id": "d1"},
    {"phrase_id": "p3", "quote": "gamma", "format": "essay", "doc_id": "d2"},
]

# Deliberately out of phrase order, and without p2.
GROUNDS = pd.DataFrame(
    {"phrase_id": ["p3", "p1"], "basis": ["evidence", "anecdote"]}
)


def _write_phrases(directory, rows=PHRASES):
    with open(os.path.join(directory, "phrases.yml"), "w") as handle:
        yaml.safe_dump(rows, handle)


def _write_grounds(directory, frame=GROUNDS):
    frame.to_parquet(os.path.join(directory, "grounds.parquet"), index=False)


def _interface_data(directory, **extra):
    data = {
        "input": {"type": "local", "index": "corpus", "data": [{"corpus": "c"}]},
        "phrases": {
            "type": "yaml",
            "filename": "phrases.yml",
            "index": "phrase_id",
        },
        "grounds": {
            "type": "parquet",
            "filename": "grounds.parquet",
            "index": "phrase_id",
        },
        "chunks": {"type": "yaml", "filename": "chunks.yml", "index": "unit_id"},
    }
    data.update(extra)
    return data


def _interface(data, directory):
    return Interface(data, directory=str(directory), user_file="_lynguine.yml")


@pytest.fixture
def stage(tmp_path, mocker):
    mocker.patch("lynguine.assess.compute.Compute.load_liquid")
    mocker.patch("lynguine.assess.compute.Compute.add_liquid_filters")
    _write_phrases(tmp_path)
    _write_grounds(tmp_path)
    interface = _interface(_interface_data(str(tmp_path)), tmp_path)
    return Compute(interface), tmp_path


def test_column_in_store_order(stage):
    compute, _ = stage
    assert compute._store_column({"store": "phrases", "column": "quote"}) == [
        "alpha",
        "beta",
        "gamma",
    ]


def test_parquet_store_column(stage):
    compute, _ = stage
    assert compute._store_column({"store": "grounds", "column": "basis"}) == [
        "evidence",
        "anecdote",
    ]


def test_index_name_as_column(stage):
    compute, _ = stage
    assert compute._store_column({"store": "phrases", "column": "phrase_id"}) == [
        "p1",
        "p2",
        "p3",
    ]


def test_align_reorders_and_fills_none(stage):
    compute, _ = stage
    spec = {"store": "grounds", "column": "basis", "align": "phrases"}
    assert compute._store_column(spec) == ["anecdote", None, "evidence"]


def test_align_needs_matching_index_names(stage):
    compute, tmp_path = stage
    with open(os.path.join(tmp_path, "chunks.yml"), "w") as handle:
        yaml.safe_dump([{"unit_id": "u1", "context": "x"}], handle)
    spec = {"store": "chunks", "column": "context", "align": "phrases"}
    with pytest.raises(ValueError, match="index names must match"):
        compute._store_column(spec)


def test_align_refuses_duplicate_index(stage):
    compute, tmp_path = stage
    _write_grounds(
        tmp_path,
        pd.DataFrame({"phrase_id": ["p1", "p1"], "basis": ["a", "b"]}),
    )
    spec = {"store": "grounds", "column": "basis", "align": "phrases"}
    with pytest.raises(ValueError, match="duplicate"):
        compute._store_column(spec)


def test_missing_file_gives_default(stage):
    compute, _ = stage
    assert compute._store_column({"store": "chunks", "column": "context"}) == []
    spec = {"store": "chunks", "column": "context", "default": ["none"]}
    assert compute._store_column(spec) == ["none"]


def test_default_is_not_shared_between_calls(stage):
    compute, _ = stage
    first = compute._store_column({"store": "chunks", "column": "context"})
    first.append("mutated")
    assert compute._store_column({"store": "chunks", "column": "context"}) == []


def test_missing_column_raises(stage):
    compute, _ = stage
    with pytest.raises(ValueError, match="no column 'nope'"):
        compute._store_column({"store": "phrases", "column": "nope"})


def test_unknown_store_lists_declared(stage):
    compute, _ = stage
    with pytest.raises(ValueError, match=r"not a declared store.*'chunks', 'grounds', 'phrases'"):
        compute._store_column({"store": "codebook", "column": "code"})


@pytest.mark.parametrize("name", ["input", "output", "data"])
def test_focused_frame_stores_are_refused(stage, name):
    compute, _ = stage
    with pytest.raises(ValueError, match="row_args or column_args"):
        compute._store_column({"store": name, "column": "corpus"})


@pytest.mark.parametrize(
    "spec, message",
    [
        ("phrases", "must be a mapping"),
        ({"store": "phrases"}, "missing 'column'"),
        ({"column": "quote"}, "missing 'store'"),
        ({"store": "phrases", "column": "quote", "colum": "x"}, "unknown keys"),
    ],
)
def test_malformed_spec(stage, spec, message):
    compute, _ = stage
    with pytest.raises(ValueError, match=message):
        compute._store_column(spec, key="quotes")


def test_directory_store_is_refused(tmp_path, mocker):
    mocker.patch("lynguine.assess.compute.Compute.load_liquid")
    mocker.patch("lynguine.assess.compute.Compute.add_liquid_filters")
    data = _interface_data(
        str(tmp_path),
        notes={"type": "yaml_directory", "source": [{"directory": "notes"}]},
    )
    compute = Compute(_interface(data, tmp_path))
    with pytest.raises(ValueError, match="directory store"):
        compute._store_column({"store": "notes", "column": "text"})


def test_path_outside_interface_directory_is_refused(tmp_path, mocker):
    mocker.patch("lynguine.assess.compute.Compute.load_liquid")
    mocker.patch("lynguine.assess.compute.Compute.add_liquid_filters")
    stage_dir = tmp_path / "stage"
    stage_dir.mkdir()
    _write_phrases(tmp_path)
    data = _interface_data(str(stage_dir))
    data["phrases"]["directory"] = ".."
    compute = Compute(_interface(data, stage_dir))
    with pytest.raises(PathEscapeError):
        compute._store_column({"store": "phrases", "column": "quote"})


def test_plain_dict_interface_is_confined_to_base_directory(tmp_path, mocker):
    mocker.patch("lynguine.assess.compute.Compute.load_liquid")
    mocker.patch("lynguine.assess.compute.Compute.add_liquid_filters")
    stage_dir = tmp_path / "stage"
    stage_dir.mkdir()
    _write_phrases(tmp_path)
    data = _interface_data(str(stage_dir), base_directory=str(stage_dir))
    compute = Compute(data)
    data["phrases"]["directory"] = ".."
    with pytest.raises(PathEscapeError):
        compute._store_column({"store": "phrases", "column": "quote"})


def test_no_store_read_at_construction(tmp_path, mocker):
    mocker.patch("lynguine.assess.compute.Compute.load_liquid")
    mocker.patch("lynguine.assess.compute.Compute.add_liquid_filters")
    _write_phrases(tmp_path)
    read = mocker.patch("lynguine.access.io.read_data")
    Compute(_interface(_interface_data(str(tmp_path)), tmp_path))
    read.assert_not_called()


def test_cache_skips_reread_until_file_changes(stage, mocker):
    compute, tmp_path = stage
    import lynguine.access.io as access_io

    read = mocker.spy(access_io, "read_data")
    spec = {"store": "phrases", "column": "quote"}
    compute._store_column(spec)
    compute._store_column(spec)
    assert read.call_count == 1

    rows = PHRASES + [
        {"phrase_id": "p4", "quote": "delta", "format": "essay", "doc_id": "d3"}
    ]
    _write_phrases(tmp_path, rows)
    path = os.path.join(tmp_path, "phrases.yml")
    stat = os.stat(path)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
    assert compute._store_column(spec) == ["alpha", "beta", "gamma", "delta"]
    assert read.call_count == 2


def test_store_args_does_not_touch_interface(stage):
    compute, _ = stage
    before = dict(compute._interface["phrases"])
    compute._store_column({"store": "phrases", "column": "quote"})
    assert dict(compute._interface["phrases"]) == before

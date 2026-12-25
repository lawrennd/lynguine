"""CIP-0037: ``columns`` option and ``read_parquet_files`` for parquet_directory."""

import os
import sys

import numpy as np
import pandas as pd
import pytest

import lynguine.access.io as io


@pytest.fixture
def pq():
    """pyarrow.parquet, skipping the test when pyarrow is not installed."""
    pytest.importorskip("pyarrow")
    import pyarrow.parquet as pq

    return pq


def _write(path, frame):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    frame.to_parquet(path, index=False)
    return str(path)


def _codebook(label, extra=None):
    """A one-row codebook shaped like the study's: array cells and a big column."""
    row = {
        "concern_labels": [[label]],
        "concern_centroids": [np.arange(4, dtype=float) + len(label)],
        "vq_spec": ["x" * 1000],
    }
    row.update(extra or {})
    return pd.DataFrame(row)


def _details(directory, **extra):
    details = {"type": "parquet_directory", "source": [{"directory": str(directory)}]}
    details.update(extra)
    return details


def test_missing_pyarrow_raises_clear_error(tmp_path, monkeypatch):
    for name in ("pyarrow", "pyarrow.parquet"):
        monkeypatch.setitem(sys.modules, name, None)
    with pytest.raises(io.PyArrowMissingError):
        io.read_parquet_files([str(tmp_path / "a.parquet")])


def test_one_row_files_give_one_row_each_with_path_fields(tmp_path, pq):
    _write(tmp_path / "a.parquet", _codebook("a"))
    _write(tmp_path / "b.parquet", _codebook("bb"))
    df = io.read_parquet_directory(_details(tmp_path))
    assert len(df) == 2
    assert list(df["sourceFilename"]) == ["a.parquet", "b.parquet"]
    assert list(df["sourceDirectory"]) == [".", "."]
    assert df["sourceRoot"].nunique() == 1
    assert [list(v) for v in df["concern_labels"]] == [["a"], ["bb"]]


def test_multi_row_files_keep_every_row(tmp_path, pq):
    _write(tmp_path / "a.parquet", pd.DataFrame({"x": [1, 2, 3]}))
    _write(tmp_path / "b.parquet", pd.DataFrame({"x": [4, 5]}))
    df = io.read_parquet_directory(_details(tmp_path))
    assert list(df["x"]) == [1, 2, 3, 4, 5]
    assert list(df["sourceFilename"]) == ["a.parquet"] * 3 + ["b.parquet"] * 2
    assert list(df.index) == [0, 1, 2, 3, 4]


def test_array_cells_stay_numpy_arrays(tmp_path, pq):
    _write(tmp_path / "a.parquet", _codebook("a"))
    df = io.read_parquet_directory(_details(tmp_path))
    cell = df.loc[0, "concern_centroids"]
    assert isinstance(cell, np.ndarray)
    np.testing.assert_array_equal(cell, np.arange(4, dtype=float) + 1)


def _projected(directory, columns, **extra):
    details = {
        "type": "parquet_directory",
        "source": [{"directory": str(directory), "columns": columns}],
    }
    details.update(extra)
    return details


def test_projection_reads_only_named_columns(tmp_path, pq, mocker):
    _write(tmp_path / "a.parquet", _codebook("a"))
    spy = mocker.spy(pq, "read_table")
    df = io.read_parquet_directory(
        _projected(tmp_path, ["concern_labels", "concern_centroids"])
    )
    assert spy.call_args.kwargs["columns"] == ["concern_labels", "concern_centroids"]
    assert "vq_spec" not in df.columns
    assert {"concern_labels", "concern_centroids"} <= set(df.columns)


def test_without_columns_everything_is_read(tmp_path, pq):
    _write(tmp_path / "a.parquet", _codebook("a"))
    df = io.read_parquet_directory(_details(tmp_path))
    assert {"concern_labels", "concern_centroids", "vq_spec"} <= set(df.columns)


def test_each_source_entry_has_its_own_projection(tmp_path, pq):
    first = tmp_path / "first"
    second = tmp_path / "second"
    _write(first / "a.parquet", _codebook("a"))
    _write(second / "b.parquet", _codebook("bb"))
    details = {
        "type": "parquet_directory",
        "source": [
            {"directory": str(first), "columns": ["concern_labels"]},
            {"directory": str(second), "columns": ["vq_spec"]},
        ],
    }
    df = io.read_parquet_directory(details)
    a = df[df["sourceFilename"] == "a.parquet"].iloc[0]
    b = df[df["sourceFilename"] == "b.parquet"].iloc[0]
    assert list(a["concern_labels"]) == ["a"] and pd.isna(a["vq_spec"])
    assert b["vq_spec"].startswith("x") and pd.isna(b["concern_labels"])


def test_top_level_columns_is_not_a_projection(tmp_path, pq, mocker):
    _write(tmp_path / "a.parquet", _codebook("a"))
    spy = mocker.spy(pq, "read_table")
    df, _ = io.read_data(_details(tmp_path, columns=["concern_labels", "extra"]))
    assert spy.call_args.kwargs["columns"] is None
    assert "vq_spec" in df.columns
    # Finalisation still creates a declared column that the files lack.
    assert "extra" in df.columns and df["extra"].isna().all()


def test_missing_column_names_file_column_and_columns(tmp_path, pq):
    path = _write(tmp_path / "a.parquet", _codebook("a"))
    with pytest.raises(ValueError) as excinfo:
        io.read_parquet_directory(_projected(tmp_path, ["concern_labels", "nope"]))
    message = str(excinfo.value)
    assert path in message
    assert '"nope"' in message
    assert "concern_labels" in message and "vq_spec" in message


def test_projected_column_colliding_with_path_field_raises(tmp_path, pq):
    _write(tmp_path / "a.parquet", _codebook("a", {"sourceFilename": ["z"]}))
    with pytest.raises(ValueError, match='"sourceFilename" is already in the data'):
        io.read_parquet_directory(_projected(tmp_path, ["sourceFilename"]))


def test_stored_column_colliding_with_path_field_raises(tmp_path, pq):
    _write(tmp_path / "a.parquet", _codebook("a", {"sourceDirectory": ["z"]}))
    with pytest.raises(ValueError, match='"sourceDirectory" is already in the data'):
        io.read_parquet_directory(_details(tmp_path))


@pytest.mark.parametrize("columns", ["concern_labels", [1, 2], ("a", 3)])
def test_malformed_columns_raise(tmp_path, pq, columns):
    _write(tmp_path / "a.parquet", _codebook("a"))
    with pytest.raises(ValueError, match="columns must be a list of column names"):
        io.read_parquet_directory(_projected(tmp_path, columns))


def test_files_are_read_in_sorted_path_order(tmp_path, pq):
    for name in ("c", "a", "b"):
        _write(tmp_path / f"{name}.parquet", pd.DataFrame({"x": [name]}))
    df = io.read_parquet_directory(_details(tmp_path))
    assert list(df["x"]) == ["a", "b", "c"]
    direct = io.read_parquet_files(
        [str(tmp_path / f"{n}.parquet") for n in ("c", "a", "b")]
    )
    assert list(direct["x"]) == ["a", "b", "c"]


def test_default_glob_is_parquet_only(tmp_path, pq):
    _write(tmp_path / "a.parquet", pd.DataFrame({"x": [1]}))
    (tmp_path / "notes.txt").write_text("not parquet")
    (tmp_path / "other.yml").write_text("x: 1\n")
    df = io.read_parquet_directory(_details(tmp_path))
    assert list(df["sourceFilename"]) == ["a.parquet"]


def test_glob_recursive_and_directory_field(tmp_path, pq):
    _write(tmp_path / "_variants" / "k60" / "corpus" / "c.parquet", pd.DataFrame({"x": [1]}))
    details = {
        "type": "parquet_directory",
        "source": [
            {
                "directory": str(tmp_path / "_variants"),
                "glob": "*/corpus/c.parquet",
            }
        ],
    }
    df = io.read_parquet_directory(details)
    assert list(df["sourceDirectory"]) == ["k60/corpus"]
    assert list(df["sourceFilename"]) == ["c.parquet"]


def test_store_fields_override_names_the_path_fields(tmp_path, pq):
    _write(tmp_path / "a.parquet", pd.DataFrame({"x": [1]}))
    df = io.read_parquet_directory(
        _details(tmp_path, store_fields={"filename": "sourceFile", "root": "r"})
    )
    assert {"sourceFile", "r", "sourceDirectory"} <= set(df.columns)
    assert "sourceFilename" not in df.columns


def test_read_parquet_files_defaults_to_source_file(tmp_path, pq):
    path = _write(tmp_path / "a.parquet", pd.DataFrame({"x": [1]}))
    df = io.read_parquet_files([path])
    assert list(df["sourceFile"]) == ["a.parquet"]


def test_repeated_files_across_sources_raise(tmp_path, pq):
    _write(tmp_path / "a.parquet", pd.DataFrame({"x": [1]}))
    details = {
        "type": "parquet_directory",
        "source": [{"directory": str(tmp_path)}, {"directory": str(tmp_path)}],
    }
    with pytest.raises(ValueError, match="repeated files"):
        io.read_parquet_directory(details)


def test_no_matching_files_gives_empty_frame(tmp_path, pq):
    assert io.read_parquet_directory(_details(tmp_path)).empty


def test_other_directory_readers_ignore_columns(tmp_path):
    (tmp_path / "a.yml").write_text("x: 1\ny: 2\n")
    df = io.read_yaml_directory(
        {"type": "yaml_directory", "source": [{"directory": str(tmp_path), "columns": ["x"]}]}
    )
    assert {"x", "y"} <= set(df.columns)


# --- Dispatch: read_data, write_data, reserved name, confinement ------------

from lynguine.access.io_types import (
    RESERVED_IO_TYPES,
    ReadOnlyIOTypeError,
    ReservedIOTypeError,
    register_io_type,
)
from lynguine.access.paths import PathEscapeError


def test_read_data_dispatches_parquet_directory(tmp_path, pq):
    _write(tmp_path / "a.parquet", pd.DataFrame({"x": [1]}))
    _write(tmp_path / "v" / "k60" / "a.parquet", pd.DataFrame({"x": [2]}))
    details = {
        "type": "parquet_directory",
        "source": [
            {"directory": str(tmp_path)},
            {"directory": str(tmp_path / "v"), "glob": "*/a.parquet"},
        ],
    }
    df, _ = io.read_data(details)
    assert sorted(df["x"]) == [1, 2]
    assert sorted(df["sourceDirectory"]) == [".", "k60"]


def test_read_data_projection_and_select_columns(tmp_path, pq):
    _write(tmp_path / "a.parquet", _codebook("a"))
    details = _projected(
        tmp_path,
        ["concern_labels", "vq_spec"],
        select_columns=["concern_labels", "sourceDirectory"],
    )
    df, _ = io.read_data(details)
    assert list(df.columns) == ["concern_labels", "sourceDirectory"]


def test_write_data_refuses_parquet_directory(tmp_path):
    with pytest.raises(ReadOnlyIOTypeError, match='"parquet_directory" is read-only.*type: parquet'):
        io.write_data(pd.DataFrame({"x": [1]}), _details(tmp_path))
    assert not any(tmp_path.iterdir())


def test_parquet_directory_is_reserved():
    assert "parquet_directory" in RESERVED_IO_TYPES
    with pytest.raises(ReservedIOTypeError):
        register_io_type("parquet_directory", read=lambda details: pd.DataFrame())


def test_glob_escaping_allowed_roots_is_refused(tmp_path, pq):
    stage = tmp_path / "stage"
    _write(tmp_path / "outside" / "a.parquet", pd.DataFrame({"x": [1]}))
    details = {
        "type": "parquet_directory",
        "allowed_roots": [str(stage)],
        "source": [{"directory": str(stage), "glob": "../outside/*.parquet"}],
    }
    stage.mkdir()
    with pytest.raises(PathEscapeError):
        io.read_data(details)


def test_directory_escaping_allowed_roots_is_refused(tmp_path, pq):
    stage = tmp_path / "stage"
    stage.mkdir()
    _write(tmp_path / "outside" / "a.parquet", pd.DataFrame({"x": [1]}))
    details = {
        "type": "parquet_directory",
        "allowed_roots": [str(stage)],
        "base_directory": str(stage),
        "source": [{"directory": "../outside"}],
    }
    with pytest.raises(PathEscapeError):
        io.read_data(details)


def test_paths_inside_allowed_roots_are_read(tmp_path, pq):
    _write(tmp_path / "sub" / "a.parquet", pd.DataFrame({"x": [1]}))
    details = {
        "type": "parquet_directory",
        "allowed_roots": [str(tmp_path)],
        "base_directory": str(tmp_path),
        "source": [{"directory": "sub"}],
    }
    df, _ = io.read_data(details)
    assert list(df["x"]) == [1]


# --- Study-shaped variant-gather flow (CIP-0037) ----------------------------

import yaml

from lynguine.assess.compute import Compute
from lynguine.assess.data import CustomDataFrame
from lynguine.config.interface import Interface

PROJECTED_CODEBOOK_COLUMNS = [
    "concern_centroids",
    "benefit_centroids",
    "concern_labels",
    "benefit_labels",
]


def _study_codebook_frame(scale, concern_labels, benefit_labels):
    """One-row codebook with vector-array centroids and heavy unprojected columns."""
    concern_vecs = [
        np.arange(4, dtype=float) * scale + idx for idx in range(len(concern_labels))
    ]
    benefit_vecs = [
        np.ones(4, dtype=float) * (scale + idx) for idx in range(len(benefit_labels))
    ]
    return pd.DataFrame(
        {
            "concern_centroids": [concern_vecs],
            "benefit_centroids": [benefit_vecs],
            "concern_labels": [list(concern_labels)],
            "benefit_labels": [list(benefit_labels)],
            "concern_assignments": [np.zeros(200, dtype=int)],
            "vq_spec": ["vq-spec-" * 500],
        }
    )


def _write_study_tree(root):
    """Write primary + two variant branches under ``root`` plus distractors."""
    branches = {
        ".": (
            root / "_data" / "corpus",
            1.0,
            ["privacy", "trust", "cost"],
            ["speed", "clarity"],
        ),
        "k60/_data/corpus": (
            root / "_variants" / "k60" / "_data" / "corpus",
            10.0,
            ["privacy", "governance"],
            ["speed"],
        ),
        "k90/_data/corpus": (
            root / "_variants" / "k90" / "_data" / "corpus",
            20.0,
            ["privacy", "trust", "cost", "safety"],
            ["speed", "clarity", "reach"],
        ),
    }
    for _, (corpus_dir, scale, concerns, benefits) in branches.items():
        _write(
            corpus_dir / "codebook.parquet",
            _study_codebook_frame(scale, concerns, benefits),
        )
    # Distractors that the two source globs must ignore.
    _write(root / "_data" / "corpus" / "phrases.parquet", pd.DataFrame({"x": [1]}))
    _write(
        root / "_variants" / "draft" / "_data" / "corpus" / "notes.parquet",
        pd.DataFrame({"x": [2]}),
    )
    return branches


def _branch_name(source_directory):
    return "primary" if source_directory == "." else source_directory.split("/")[0]


def test_variant_gather_interface_flow(tmp_path, pq, mocker):
    branches = _write_study_tree(tmp_path)
    flow = {
        "input": {
            "type": "parquet_directory",
            "index": "sourceDirectory",
            "source": [
                {
                    "directory": "_data/corpus",
                    "glob": "codebook.parquet",
                    "columns": PROJECTED_CODEBOOK_COLUMNS,
                },
                {
                    "directory": "_variants",
                    "glob": "*/_data/corpus/codebook.parquet",
                    "columns": PROJECTED_CODEBOOK_COLUMNS,
                },
            ],
        }
    }
    (tmp_path / "_lynguine.yml").write_text(yaml.safe_dump(flow), encoding="utf-8")

    spy = mocker.spy(pq, "read_table")
    interface = Interface.from_file(user_file="_lynguine.yml", directory=str(tmp_path))
    cdf = CustomDataFrame.from_flow(interface)

    # Projection happened at read time on all three files.
    assert spy.call_count == 3
    for call in spy.call_args_list:
        assert call.kwargs["columns"] == PROJECTED_CODEBOOK_COLUMNS

    # One row per branch, indexed by sourceDirectory; primary is distinct.
    assert cdf.index.name == "sourceDirectory"
    assert list(cdf.index) == [".", "k60/_data/corpus", "k90/_data/corpus"]
    assert [_branch_name(d) for d in cdf.index] == ["primary", "k60", "k90"]

    # Unprojected columns never enter the frame.
    for dropped in ("concern_assignments", "vq_spec"):
        assert dropped not in cdf.columns
        assert dropped not in cdf._d["input"].columns

    # Array-valued centroid and label cells survive intact for every branch.
    for source_dir, (_, scale, concerns, benefits) in branches.items():
        cdf.set_index(source_dir)
        c_vecs = cdf.get_value_column("concern_centroids")
        b_vecs = cdf.get_value_column("benefit_centroids")
        c_labels = cdf.get_value_column("concern_labels")
        b_labels = cdf.get_value_column("benefit_labels")

        assert isinstance(c_vecs, np.ndarray) and len(c_vecs) == len(concerns)
        assert isinstance(c_vecs[0], np.ndarray)
        np.testing.assert_array_equal(c_vecs[0], np.arange(4, dtype=float) * scale)
        assert isinstance(b_vecs, np.ndarray) and len(b_vecs) == len(benefits)
        np.testing.assert_array_equal(b_vecs[0], np.ones(4, dtype=float) * scale)
        assert isinstance(c_labels, np.ndarray) and list(c_labels) == concerns
        assert isinstance(b_labels, np.ndarray) and list(b_labels) == benefits


def test_variant_gather_exclude_skips_variant_branch(tmp_path, pq):
    _write_study_tree(tmp_path)
    _write(
        tmp_path / "_variants" / "archived" / "_data" / "corpus" / "codebook.parquet",
        _study_codebook_frame(99.0, ["stale"], ["stale"]),
    )
    flow = {
        "input": {
            "type": "parquet_directory",
            "index": "sourceDirectory",
            "source": [
                {
                    "directory": "_data/corpus",
                    "glob": "codebook.parquet",
                    "columns": PROJECTED_CODEBOOK_COLUMNS,
                },
                {
                    "directory": "_variants",
                    "glob": "*/_data/corpus/codebook.parquet",
                    "exclude": ["archived/**"],
                    "columns": PROJECTED_CODEBOOK_COLUMNS,
                },
            ],
        }
    }
    (tmp_path / "_lynguine.yml").write_text(yaml.safe_dump(flow), encoding="utf-8")
    interface = Interface.from_file(user_file="_lynguine.yml", directory=str(tmp_path))
    cdf = CustomDataFrame.from_flow(interface)
    assert [_branch_name(d) for d in cdf.index] == ["primary", "k60", "k90"]


def test_variant_gather_hstack_with_yaml_stores_and_compute(tmp_path, pq, mocker):
    """Gather codebook.parquet + lenses.yml + multiverse_arms.yml across branches."""
    branches = _write_study_tree(tmp_path)
    for idx, (_, (corpus_dir, _, concerns, _)) in enumerate(branches.items(), start=1):
        (corpus_dir / "lenses.yml").write_text(
            yaml.safe_dump({"lens_theme": f"theme-{len(concerns)}"}),
            encoding="utf-8",
        )
        (corpus_dir / "multiverse_arms.yml").write_text(
            yaml.safe_dump([{"arm": f"a{k}"} for k in range(idx)]),
            encoding="utf-8",
        )

    flow = {
        "input": {
            "type": "hstack",
            "index": "sourceDirectory",
            "specifications": [
                {
                    "type": "parquet_directory",
                    "index": "sourceDirectory",
                    "source": [
                        {
                            "directory": "_data/corpus",
                            "glob": "codebook.parquet",
                            "columns": PROJECTED_CODEBOOK_COLUMNS,
                        },
                        {
                            "directory": "_variants",
                            "glob": "*/_data/corpus/codebook.parquet",
                            "columns": PROJECTED_CODEBOOK_COLUMNS,
                        },
                    ],
                },
                {
                    "type": "yaml_directory",
                    "index": "sourceDirectory",
                    "source": [
                        {"directory": "_data/corpus", "glob": "lenses.yml"},
                        {"directory": "_variants", "glob": "*/_data/corpus/lenses.yml"},
                    ],
                },
                {
                    "type": "yaml_directory",
                    "index": "sourceDirectory",
                    "payload_field": "arms",
                    "source": [
                        {"directory": "_data/corpus", "glob": "multiverse_arms.yml"},
                        {
                            "directory": "_variants",
                            "glob": "*/_data/corpus/multiverse_arms.yml",
                        },
                    ],
                },
            ],
        },
        "output": {
            "type": "yaml",
            "directory": ".",
            "filename": "branch_summary.yml",
            "index": "sourceDirectory",
            "columns": ["branch", "n_concerns", "n_arms"],
        },
        "compute": [
            {
                "function": "summarise_branch",
                "field": ["branch", "n_concerns", "n_arms"],
                "row_args": {
                    "source_dir": "sourceDirectory",
                    "centroids": "concern_centroids",
                    "arms": "arms",
                },
            }
        ],
    }
    (tmp_path / "_lynguine.yml").write_text(yaml.safe_dump(flow), encoding="utf-8")

    interface = Interface.from_file(user_file="_lynguine.yml", directory=str(tmp_path))
    cdf = CustomDataFrame.from_flow(interface)

    mocker.patch.object(Compute, "load_liquid")
    mocker.patch.object(Compute, "add_liquid_filters")
    compute = Compute(interface)
    mocker.patch.object(
        compute,
        "_compute_functions_list",
        return_value=[
            {
                "name": "summarise_branch",
                "function": lambda source_dir, centroids, arms: (
                    _branch_name(source_dir),
                    int(len(centroids)),
                    len(arms),
                ),
                "default_args": {},
                "context": False,
            }
        ],
    )
    compute.run_all(cdf, interface)
    cdf.save_flows()

    saved = yaml.safe_load((tmp_path / "branch_summary.yml").read_text(encoding="utf-8"))
    by_branch = {row["branch"]: row for row in saved}
    assert set(by_branch) == {"primary", "k60", "k90"}
    assert by_branch["primary"]["n_concerns"] == 3 and by_branch["primary"]["n_arms"] == 1
    assert by_branch["k60"]["n_concerns"] == 2 and by_branch["k60"]["n_arms"] == 2
    assert by_branch["k90"]["n_concerns"] == 4 and by_branch["k90"]["n_arms"] == 3


def test_hstack_propagates_base_directory_and_confinement(tmp_path):
    stage = tmp_path / "stage"
    stage.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.yml").write_text("x: 1\n", encoding="utf-8")
    details = {
        "type": "hstack",
        "base_directory": str(stage),
        "allowed_roots": [str(stage)],
        "specifications": [
            {
                "type": "yaml",
                "filename": "../outside/secret.yml",
                "unbounded_paths": True,
            }
        ],
    }
    with pytest.raises(PathEscapeError):
        io.read_data(details)


"""Tests for CIP-0028 singleton ``output`` reduction (``select:``) and ``save_cache_flows``."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from lynguine.assess.compute import Compute
from lynguine.assess.data import CustomDataFrame
from lynguine.config.interface import Interface

requires_pyarrow = pytest.mark.skipif(
    importlib.util.find_spec("pyarrow") is None,
    reason="parquet tests need lynguine[parquet] (pyarrow)",
)


def _write_yaml(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(payload, handle, sort_keys=False)


def _load_iface(tmp_path: Path, filename: str) -> Interface:
    return Interface.from_file(
        user_file=filename,
        directory=str(tmp_path),
        allowed_roots=[str(tmp_path)],
    )


class _ReduceCompute(Compute):
    def _compute_functions_list(self):
        base = super()._compute_functions_list()
        base.append(
            {
                "name": "toy_cluster_summary",
                "function": self._toy_cluster_summary,
                "default_args": {},
                "docstr": "Summarise tall phrase columns into corpus-level outputs.",
            }
        )
        return base

    @staticmethod
    def _toy_cluster_summary(embeddings, phrases, kinds, k=2):
        mat = np.vstack([np.asarray(v, dtype=np.float32) for v in embeddings])
        centroids = [
            mat[: len(mat) // 2].mean(axis=0).astype(np.float32).tolist(),
            mat[len(mat) // 2 :].mean(axis=0).astype(np.float32).tolist(),
        ]
        n_phrases = int(len(list(phrases)) + int(k) * 0)
        counts = {
            "concern": int(sum(1 for x in kinds if x == "concern")),
            "benefit": int(sum(1 for x in kinds if x == "benefit")),
            "k": int(k),
            "n_phrases": len(list(phrases)),
        }
        return centroids, n_phrases, counts


def test_singleton_output_requires_explicit_index(tmp_path: Path):
    _write_yaml(
        tmp_path / "phrases.yml",
        [{"phrase_id": "p1", "phrase": "hello"}],
    )
    _write_yaml(
        tmp_path / "bad_reduce.yml",
        {
            "input": {"type": "yaml", "directory": ".", "filename": "phrases.yml", "index": "phrase_id"},
            "output": {
                "type": "parquet",
                "directory": ".",
                "filename": "codebook.parquet",
                "select": "corpus",
                "columns": ["summary"],
            },
        },
    )

    iface = _load_iface(tmp_path, "bad_reduce.yml")
    with pytest.raises(ValueError, match="index"):
        CustomDataFrame.from_flow(iface)


@requires_pyarrow
def test_tall_input_reduces_to_singleton_parquet_and_composes_downstream(tmp_path: Path):
    tall = pd.DataFrame(
        [
            {
                "phrase_id": f"p{i}",
                "phrase": f"phrase {i}",
                "kind": "concern" if i % 2 == 0 else "benefit",
                "embedding": np.array([float(i), float(i + 1), 0.5], dtype=np.float32),
            }
            for i in range(12)
        ]
    ).set_index("phrase_id")
    tall.to_parquet(tmp_path / "embeds.parquet")

    _write_yaml(
        tmp_path / "params.yml",
        [{"index": "pub-dialogue-v1", "n_vq": 4}],
    )
    _write_yaml(
        tmp_path / "02_embed.yml",
        {
            "input": {"type": "parquet", "directory": ".", "filename": "embeds.parquet", "index": "phrase_id"},
        },
    )
    _write_yaml(
        tmp_path / "03_cluster.yml",
        {
            "inherit": {"directory": ".", "filename": "02_embed.yml"},
            "parameters": {
                "type": "yaml",
                "directory": ".",
                "filename": "params.yml",
                "index": "index",
                "select": "pub-dialogue-v1",
            },
            "output": {
                "type": "parquet",
                "directory": ".",
                "filename": "codebook.parquet",
                "index": "Name",
                "select": "corpus",
                "columns": ["centroids", "n_phrases", "cluster_counts"],
            },
            "compute": [
                {
                    "function": "toy_cluster_summary",
                    "field": ["centroids", "n_phrases", "cluster_counts"],
                    "refresh": True,
                    "column_args": {
                        "embeddings": "embedding",
                        "phrases": "phrase",
                        "kinds": "kind",
                    },
                    "row_args": {"k": "n_vq"},
                }
            ],
        },
    )

    cluster_iface = _load_iface(tmp_path, "03_cluster.yml")
    cdf = CustomDataFrame.from_flow(cluster_iface, compute_cls=_ReduceCompute)
    assert len(cdf.index) == 12
    assert list(cdf.index[:3]) == ["p0", "p1", "p2"]

    # Run column_args reduction while focused on an arbitrary tall row.
    cdf.set_index("p5")
    cdf.compute.run(cdf, cluster_iface)

    assert cdf.get_value_column("n_phrases") == 12
    assert cdf.get_value_column("cluster_counts") == {
        "concern": 6,
        "benefit": 6,
        "k": 4,
        "n_phrases": 12,
    }
    assert len(cdf.get_value_column("centroids")) == 2
    assert len(cdf.get_value_column("centroids")[0]) == 3

    cdf.save_flows()

    # On-disk codebook.parquet has exactly 1 row indexed by Name == "corpus".
    saved = pd.read_parquet(tmp_path / "codebook.parquet")
    assert len(saved) == 1
    assert saved.index.name == "Name" or "Name" in saved.columns

    # Reloading 03_cluster restores singleton output values across all tall rows.
    reloaded = CustomDataFrame.from_flow(cluster_iface, compute_cls=_ReduceCompute)
    reloaded.set_index("p0")
    assert int(reloaded.get_value_column("n_phrases")) == 12
    assert len(reloaded.get_value_column("centroids")) == 2
    assert json.loads(reloaded.get_value_column("cluster_counts"))["n_phrases"] == 12

    # Inheriting 03_cluster without `along` raises because output is singleton vs tall input.
    _write_yaml(
        tmp_path / "04_bad.yml",
        {"inherit": {"directory": ".", "filename": "03_cluster.yml"}},
    )
    with pytest.raises(ValueError, match="along"):
        _load_iface(tmp_path, "04_bad.yml")

    # 04_grain: `along: output` loads only the 1-row codebook (even if embeds.parquet is deleted!).
    _write_yaml(
        tmp_path / "04_grain.yml",
        {
            "inherit": {
                "directory": ".",
                "filename": "03_cluster.yml",
                "along": "output",
            },
            "output": {
                "type": "yaml",
                "directory": ".",
                "filename": "taxonomy.yml",
                "index": "Name",
                "columns": ["lens_note"],
            },
        },
    )
    embeds_backup = tmp_path / "embeds.parquet.bak"
    (tmp_path / "embeds.parquet").rename(embeds_backup)
    try:
        grain_iface = _load_iface(tmp_path, "04_grain.yml")
        grain_cdf = CustomDataFrame.from_flow(grain_iface)
        assert list(grain_cdf.index) == ["corpus"]
        grain_cdf.set_index("corpus")
        assert int(grain_cdf.get_value_column("n_phrases")) == 12
        assert len(grain_cdf.get_value_column("centroids")) == 2
    finally:
        embeds_backup.rename(tmp_path / "embeds.parquet")

    # 06_distance: `along: input` keeps the 12 phrase rows and broadcasts codebook as constants.
    _write_yaml(
        tmp_path / "06_distance.yml",
        {
            "inherit": {
                "directory": ".",
                "filename": "03_cluster.yml",
                "along": "input",
            },
            "output": {
                "type": "parquet",
                "directory": ".",
                "filename": "distances.parquet",
                "index": "Name",
                "select": "corpus",
                "columns": ["jsd"],
            },
        },
    )
    dist_iface = _load_iface(tmp_path, "06_distance.yml")
    dist_cdf = CustomDataFrame.from_flow(dist_iface)
    assert len(dist_cdf.index) == 12
    dist_cdf.set_index("p9")
    assert dist_cdf.get_value_column("phrase") == "phrase 9"
    assert int(dist_cdf.get_value_column("n_vq")) == 4
    assert int(dist_cdf.get_value_column("n_phrases")) == 12
    assert len(dist_cdf.get_value_column("centroids")) == 2
    assert not dist_cdf.ismutable("centroids")


@requires_pyarrow
def test_save_cache_flows_writes_only_cache(tmp_path: Path):
    _write_yaml(
        tmp_path / "units.yml",
        [{"unit_id": "u1", "text": "alpha"}, {"unit_id": "u2", "text": "beta"}],
    )
    _write_yaml(
        tmp_path / "params.yml",
        [{"index": "default", "temperature": 0.0}],
    )
    _write_yaml(
        tmp_path / "flow.yml",
        {
            "input": {"type": "yaml", "directory": ".", "filename": "units.yml", "index": "unit_id"},
            "parameters": {
                "type": "yaml",
                "directory": ".",
                "filename": "params.yml",
                "index": "index",
                "select": "default",
            },
            "cache": {
                "type": "yaml",
                "directory": ".",
                "filename": "cache.yml",
                "index": "unit_id",
                "columns": ["_draft"],
            },
            "output": {
                "type": "parquet",
                "directory": ".",
                "filename": "out.parquet",
                "index": "unit_id",
                "columns": ["final"],
            },
        },
    )

    iface = _load_iface(tmp_path, "flow.yml")
    cdf = CustomDataFrame.from_flow(iface)
    params_mtime_before = (tmp_path / "params.yml").stat().st_mtime_ns

    cdf.set_index("u1")
    cdf.set_value_column("draft-one", "_draft")
    cdf.set_value_column("final-one", "final")
    cdf.save_cache_flows()

    assert (tmp_path / "cache.yml").exists()
    assert not (tmp_path / "out.parquet").exists()
    assert (tmp_path / "params.yml").stat().st_mtime_ns == params_mtime_before

    # Full save_flows still writes output afterwards.
    cdf.save_flows()
    assert (tmp_path / "out.parquet").exists()


def test_singleton_output_setitem_creates_singleton_cache_series(tmp_path: Path):
    """Transient precompute targets assigned via __setitem__ stay singleton on reduction stages."""
    _write_yaml(
        tmp_path / "phrases.yml",
        [
            {"phrase_id": "p1", "phrase": "alpha"},
            {"phrase_id": "p2", "phrase": "beta"},
            {"phrase_id": "p3", "phrase": "gamma"},
        ],
    )
    _write_yaml(
        tmp_path / "reduce.yml",
        {
            "input": {
                "type": "yaml",
                "directory": ".",
                "filename": "phrases.yml",
                "index": "phrase_id",
            },
            "output": {
                "type": "yaml",
                "directory": ".",
                "filename": "codebook.yml",
                "index": "Name",
                "select": "corpus",
                "columns": ["cluster_ids"],
            },
        },
    )

    cdf = CustomDataFrame.from_flow(_load_iface(tmp_path, "reduce.yml"))
    cdf["vq_spec"] = None
    assert isinstance(cdf._d["cache"], pd.Series)
    cdf.set_value_column({"chart": "ok"}, "vq_spec")
    assert cdf.get_value_column("vq_spec") == {"chart": "ok"}
    cdf["vq_spec"] = {"chart": "updated"}
    assert cdf.get_value_column("vq_spec") == {"chart": "updated"}

    # column_args naming the DataFrame index (phrase_id) resolves the full index Series.
    cdf.set_column("phrase_id")
    assert list(cdf.get_column_values()) == ["p1", "p2", "p3"]

    # column_args Series values coerce cleanly when compute specs declare arg_types.
    from lynguine.assess.compute import _coerce_compute_arg

    cdf.set_column("phrase")
    coerced_phrases = _coerce_compute_arg("phrases", cdf.get_column_values(), "sequence")
    assert coerced_phrases == ["alpha", "beta", "gamma"]

    emb_series = pd.Series(
        [np.array([1.0, 0.0]), np.array([0.0, 1.0])],
        index=["p1", "p2"],
    )
    coerced_mat = _coerce_compute_arg("embeddings", emb_series, "array")
    assert isinstance(coerced_mat, np.ndarray)
    assert coerced_mat.shape == (2, 2)


@requires_pyarrow
def test_singleton_select_save_preserves_sibling_rows_parquet_and_yaml(tmp_path: Path):
    """from_flow -> save_flows -> from_flow on select: updates only that row and keeps siblings."""
    from lynguine.access import io

    _write_yaml(
        tmp_path / "phrases.yml",
        [{"phrase_id": "p1", "phrase": "alpha"}, {"phrase_id": "p2", "phrase": "beta"}],
    )
    seeded_codebook = pd.DataFrame(
        {
            "Name": ["a", "b"],
            "centroids": [[[1.0, 2.0]], [[3.0, 4.0]]],
            "labels": [["old-a"], ["keep-b"]],
            "only_on_b": [None, "preserved"],
        }
    )
    io.write_data(
        seeded_codebook,
        {
            "type": "parquet",
            "directory": ".",
            "base_directory": str(tmp_path),
            "filename": "codebook.parquet",
            "index": "Name",
        },
    )
    _write_yaml(
        tmp_path / "params.yml",
        [
            {"index": "prof_a", "k": 2},
            {"index": "prof_b", "k": 8},
        ],
    )

    def _stage_cfg(sel_key: str, param_sel: str = "prof_a") -> dict:
        return {
            "input": {
                "type": "yaml",
                "directory": ".",
                "filename": "phrases.yml",
                "index": "phrase_id",
            },
            "parameters": {
                "type": "yaml",
                "directory": ".",
                "filename": "params.yml",
                "index": "index",
                "select": param_sel,
            },
            "output": {
                "type": "parquet",
                "directory": ".",
                "filename": "codebook.parquet",
                "index": "Name",
                "select": sel_key,
                "columns": ["centroids", "labels"],
            },
        }

    _write_yaml(tmp_path / "stage_a.yml", _stage_cfg("a", "prof_a"))
    cdf_a = CustomDataFrame.from_flow(_load_iface(tmp_path, "stage_a.yml"))
    assert list(cdf_a.get_value_column("labels")) == ["old-a"]
    cdf_a.set_value_column(["updated-a"], "labels")
    cdf_a.set_value_column(4, "k")
    cdf_a.save_flows()

    # Append a brand-new row key 'c' into the same multi-row codebook.parquet.
    _write_yaml(tmp_path / "stage_c.yml", _stage_cfg("c", "prof_b"))
    cdf_c = CustomDataFrame.from_flow(_load_iface(tmp_path, "stage_c.yml"))
    assert int(cdf_c.get_value_column("k")) == 8
    cdf_c.set_value_column([[5.0, 6.0]], "centroids")
    cdf_c.set_value_column(["added-c"], "labels")
    cdf_c.save_flows()

    # Reload full codebook.parquet and verify all three rows + sibling-only column survived.
    _write_yaml(
        tmp_path / "read_all.yml",
        {
            "input": {
                "type": "parquet",
                "directory": ".",
                "filename": "codebook.parquet",
                "index": "Name",
            }
        },
    )
    all_rows = CustomDataFrame.from_flow(_load_iface(tmp_path, "read_all.yml"))
    assert list(all_rows.index) == ["a", "b", "c"]
    assert list(all_rows.at["a", "labels"]) == ["updated-a"]
    assert np.allclose(all_rows.at["a", "centroids"][0], [1.0, 2.0])
    assert list(all_rows.at["b", "labels"]) == ["keep-b"]
    assert np.allclose(all_rows.at["b", "centroids"][0], [3.0, 4.0])
    assert all_rows.at["b", "only_on_b"] == "preserved"
    assert list(all_rows.at["c", "labels"]) == ["added-c"]

    saved_params = yaml.safe_load((tmp_path / "params.yml").read_text(encoding="utf-8"))
    by_idx = {entry["index"]: entry for entry in saved_params}
    assert by_idx["prof_a"]["k"] == 4
    assert by_idx["prof_b"]["k"] == 8

    # Duplicate existing keys on disk collapse cleanly to one updated row on save.
    _write_yaml(
        tmp_path / "dup_params.yml",
        [
            {"index": "prof_a", "k": 1},
            {"index": "prof_a", "k": 2},
            {"index": "prof_b", "k": 9},
        ],
    )
    dup_cfg = _stage_cfg("a", "prof_a")
    dup_cfg["parameters"]["filename"] = "dup_params.yml"
    _write_yaml(tmp_path / "stage_dup.yml", dup_cfg)
    cdf_dup = CustomDataFrame.from_flow(_load_iface(tmp_path, "stage_dup.yml"))
    cdf_dup.set_value_column(7, "k")
    cdf_dup.save_flows()
    deduped = yaml.safe_load((tmp_path / "dup_params.yml").read_text(encoding="utf-8"))
    assert [entry["index"] for entry in deduped] == ["prof_a", "prof_b"]
    assert deduped[0]["k"] == 7
    assert deduped[1]["k"] == 9

    # Direct _parameter_series_for_write stamps base_directory, handles missing index col, and adds new columns.
    _write_yaml(tmp_path / "no_idx.yml", [{"legacy": "v1"}])
    bare = CustomDataFrame(pd.DataFrame({"x": [1]}, index=["r0"]), colspecs={"input": ["x"]})
    bare.interface = {"base_directory": str(tmp_path)}
    upserted = bare._parameter_series_for_write(
        pd.Series({"added_col": 42}),
        {"type": "yaml", "filename": "no_idx.yml", "directory": ".", "index": "Name", "select": "new_key"},
    )
    assert list(upserted["Name"]) == [0, "new_key"]
    assert upserted.loc["new_key", "added_col"] == 42







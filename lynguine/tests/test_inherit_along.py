"""Tests for CIP-0028 ``inherit.along`` key morphisms and multi-hop inheritance."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pandas as pd
import pytest
import yaml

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


def test_inherit_same_grain_without_along_succeeds(tmp_path: Path):
    _write_yaml(
        tmp_path / "docs.yml",
        [{"Name": "d1", "title": "Alpha"}, {"Name": "d2", "title": "Beta"}],
    )
    _write_yaml(
        tmp_path / "manifest.yml",
        [{"Name": "d1", "status": "ok"}, {"Name": "d2", "status": "ok"}],
    )
    _write_yaml(
        tmp_path / "00_fetch.yml",
        {
            "input": {"type": "yaml", "directory": ".", "filename": "docs.yml", "index": "Name"},
            "output": {"type": "yaml", "directory": ".", "filename": "manifest.yml", "index": "Name"},
        },
    )
    _write_yaml(
        tmp_path / "01_next.yml",
        {
            "inherit": {"directory": ".", "filename": "00_fetch.yml"},
            "output": {"type": "yaml", "directory": ".", "filename": "next.yml", "index": "Name", "columns": ["note"]},
        },
    )

    iface = _load_iface(tmp_path, "01_next.yml")
    cdf = CustomDataFrame.from_flow(iface)
    assert list(cdf.index) == ["d1", "d2"]
    cdf.set_index("d1")
    assert cdf.get_value_column("title") == "Alpha"
    assert cdf.get_value_column("status") == "ok"


def test_inherit_explode_parent_without_along_raises_tripwire(tmp_path: Path):
    _write_yaml(
        tmp_path / "01_chunk.yml",
        {
            "input": {"type": "yaml", "directory": ".", "filename": "docs.yml", "index": "Name"},
            "output": {
                "type": "yaml",
                "directory": ".",
                "filename": "chunks.yml",
                "index": "unit_id",
                "explode": {"field": "units", "inherit": ["Name"], "index": "unit_id"},
            },
        },
    )
    _write_yaml(
        tmp_path / "02_extract.yml",
        {
            "inherit": {"directory": ".", "filename": "01_chunk.yml"},
        },
    )

    with pytest.raises(ValueError, match="along"):
        _load_iface(tmp_path, "02_extract.yml")


def test_inherit_explode_parent_with_ignore_output_skips_tripwire(tmp_path: Path):
    _write_yaml(tmp_path / "docs.yml", [{"Name": "d1", "title": "Alpha"}])
    _write_yaml(
        tmp_path / "01_chunk.yml",
        {
            "input": {"type": "yaml", "directory": ".", "filename": "docs.yml", "index": "Name"},
            "output": {
                "type": "yaml",
                "directory": ".",
                "filename": "chunks.yml",
                "index": "unit_id",
                "explode": {"field": "units", "inherit": ["Name"], "index": "unit_id"},
            },
        },
    )
    _write_yaml(
        tmp_path / "02_doc_audit.yml",
        {
            "inherit": {
                "directory": ".",
                "filename": "01_chunk.yml",
                "ignore": ["output"],
            },
        },
    )

    iface = _load_iface(tmp_path, "02_doc_audit.yml")
    cdf = CustomDataFrame.from_flow(iface)
    assert list(cdf.index) == ["d1"]


def test_inherit_along_output_promotes_exploded_store_cleanly(tmp_path: Path):
    _write_yaml(
        tmp_path / "chunks.yml",
        [
            {"unit_id": "u1", "Name": "d1", "text": "First chunk"},
            {"unit_id": "u2", "Name": "d1", "text": "Second chunk"},
        ],
    )
    _write_yaml(
        tmp_path / "01_chunk.yml",
        {
            "input": {"type": "yaml", "directory": ".", "filename": "missing_docs.yml", "index": "Name"},
            "output": {
                "type": "yaml",
                "directory": ".",
                "filename": "chunks.yml",
                "index": "unit_id",
                "explode": {"field": "units", "inherit": ["Name"], "index": "unit_id"},
            },
        },
    )
    _write_yaml(
        tmp_path / "02_extract.yml",
        {
            "inherit": {
                "directory": ".",
                "filename": "01_chunk.yml",
                "along": "output",
            },
            "output": {
                "type": "yaml",
                "directory": ".",
                "filename": "extracts.yml",
                "index": "unit_id",
                "columns": ["extract_notes"],
            },
        },
    )

    iface = _load_iface(tmp_path, "02_extract.yml")
    assert "explode" not in iface["input"]
    cdf = CustomDataFrame.from_flow(iface)
    assert list(cdf.index) == ["u1", "u2"]
    cdf.set_index("u2")
    assert cdf.get_value_column("text") == "Second chunk"


@requires_pyarrow
def test_multihop_along_foreign_key_pullback_and_save_isolation(tmp_path: Path):
    """4-stage chain: 01_chunk -> 02_extract -> 02_phrases -> 02_embed -> 03_check."""
    _write_yaml(
        tmp_path / "chunks.yml",
        [
            {"unit_id": "u1", "doc_id": "docA", "year": 2024, "technology": "ai", "text": "Chunk 1"},
            {"unit_id": "u2", "doc_id": "docB", "year": 2025, "technology": "bio", "text": "Chunk 2"},
        ],
    )
    pd.DataFrame(
        [
            {"unit_id": "u1", "extract_notes": "n1"},
            {"unit_id": "u2", "extract_notes": "n2"},
        ]
    ).set_index("unit_id").to_parquet(tmp_path / "extracts.parquet")
    pd.DataFrame(
        [
            {"phrase_id": "p1", "unit_id": "u1", "phrase": "privacy risk", "kind": "concern"},
            {"phrase_id": "p2", "unit_id": "u1", "phrase": "faster triage", "kind": "benefit"},
            {"phrase_id": "p3", "unit_id": "u2", "phrase": "biosafety gap", "kind": "concern"},
        ]
    ).set_index("phrase_id").to_parquet(tmp_path / "phrases.parquet")

    _write_yaml(
        tmp_path / "01_chunk.yml",
        {
            "input": {"type": "yaml", "directory": ".", "filename": "unused_docs.yml", "index": "Name"},
            "output": {
                "type": "yaml",
                "directory": ".",
                "filename": "chunks.yml",
                "index": "unit_id",
                "explode": {"field": "units", "inherit": ["Name"], "index": "unit_id"},
            },
        },
    )
    _write_yaml(
        tmp_path / "02_extract.yml",
        {
            "inherit": {"directory": ".", "filename": "01_chunk.yml", "along": "output"},
            "output": {
                "type": "parquet",
                "directory": ".",
                "filename": "extracts.parquet",
                "index": "unit_id",
                "columns": ["extract_notes"],
            },
        },
    )
    _write_yaml(
        tmp_path / "02_phrases.yml",
        {
            "inherit": {"directory": ".", "filename": "02_extract.yml"},
            "output": {
                "type": "parquet",
                "directory": ".",
                "filename": "phrases.parquet",
                "index": "phrase_id",
                "explode": {
                    "field": "extraction_phrases",
                    "inherit": ["unit_id"],
                    "index": "phrase_id",
                },
                "columns": ["phrase", "kind"],
            },
        },
    )
    _write_yaml(
        tmp_path / "02_embed.yml",
        {
            "inherit": {
                "directory": ".",
                "filename": "02_phrases.yml",
                "along": {"key": "unit_id"},
            },
            "output": {
                "type": "parquet",
                "directory": ".",
                "filename": "embeds.parquet",
                "index": "phrase_id",
                "columns": ["embedding"],
            },
        },
    )

    embed_iface = _load_iface(tmp_path, "02_embed.yml")
    embed_cdf = CustomDataFrame.from_flow(embed_iface)
    assert list(embed_cdf.index) == ["p1", "p2", "p3"]

    # Unit columns arrive via foreign-key pullback view and are immutable input.
    embed_cdf.set_index("p2")
    assert embed_cdf.get_value_column("phrase") == "faster triage"
    assert embed_cdf.get_value_column("doc_id") == "docA"
    assert embed_cdf.get_value_column("technology") == "ai"
    assert embed_cdf.get_value_column("extract_notes") == "n1"
    assert not embed_cdf.ismutable("doc_id")

    for pid, vec in [("p1", [1.0, 0.0]), ("p2", [0.0, 1.0]), ("p3", [0.5, 0.5])]:
        embed_cdf.set_index(pid)
        embed_cdf.set_value_column(vec, "embedding")
    embed_cdf.save_flows()

    # Saved embeds.parquet stores only phrase_id + embedding, not pulled-back unit columns.
    saved_embeds = pd.read_parquet(tmp_path / "embeds.parquet")
    assert "doc_id" not in saved_embeds.columns
    assert "technology" not in saved_embeds.columns
    assert "embedding" in saved_embeds.columns
    assert len(saved_embeds) == 3

    # Next stage inheriting 02_embed (identity on phrase_id) sees phrases + metadata + embeddings.
    _write_yaml(
        tmp_path / "03_downstream.yml",
        {
            "inherit": {"directory": ".", "filename": "02_embed.yml"},
            "output": {
                "type": "parquet",
                "directory": ".",
                "filename": "down.parquet",
                "index": "phrase_id",
                "columns": ["flag"],
            },
        },
    )
    down_iface = _load_iface(tmp_path, "03_downstream.yml")
    down_cdf = CustomDataFrame.from_flow(down_iface)
    assert list(down_cdf.index) == ["p1", "p2", "p3"]
    down_cdf.set_index("p3")
    assert down_cdf.get_value_column("doc_id") == "docB"
    assert list(down_cdf.get_value_column("embedding")) == [0.5, 0.5]


@requires_pyarrow
def test_inherit_along_pack_promotes_parent_pack(tmp_path: Path):
    pd.DataFrame(
        [{"Name": "corpus", "phrases": ["a", "b"], "kinds": ["concern", "benefit"]}]
    ).set_index("Name").to_parquet(tmp_path / "records.parquet")

    _write_yaml(
        tmp_path / "02_embed_legacy.yml",
        {
            "input": {"type": "yaml", "directory": ".", "filename": "unused.yml", "index": "unit_id"},
            "output": {"type": "parquet", "directory": ".", "filename": "unused_out.parquet", "index": "unit_id"},
            "pack": {
                "type": "parquet",
                "directory": ".",
                "filename": "records.parquet",
                "index": "Name",
                "pack": {"columns": {"phrases": "phrase", "kinds": "kind"}, "index_value": "corpus"},
            },
        },
    )
    _write_yaml(
        tmp_path / "03_legacy_consumer.yml",
        {
            "inherit": {
                "directory": ".",
                "filename": "02_embed_legacy.yml",
                "along": "pack",
            },
        },
    )

    iface = _load_iface(tmp_path, "03_legacy_consumer.yml")
    cdf = CustomDataFrame.from_flow(iface)
    assert list(cdf.index) == ["corpus"]
    cdf.set_index("corpus")
    assert list(cdf.get_value_column("phrases")) == ["a", "b"]


def test_child_along_key_does_not_inherit_or_write_parent_cache_or_compute(tmp_path: Path):
    """Grain-changing child never inherits parent cache or compute or pollutes parent cache on save."""
    _write_yaml(
        tmp_path / "units.yml",
        [{"unit_id": "u1", "doc_id": "d1"}, {"unit_id": "u2", "doc_id": "d2"}],
    )
    _write_yaml(
        tmp_path / "parent_cache.yml",
        [{"unit_id": "u1", "_scratch": "keep-u1"}, {"unit_id": "u2", "_scratch": "keep-u2"}],
    )
    _write_yaml(
        tmp_path / "phrases.yml",
        [
            {"phrase_id": "p1", "unit_id": "u1", "phrase": "hello"},
            {"phrase_id": "p2", "unit_id": "u2", "phrase": "world"},
        ],
    )
    _write_yaml(
        tmp_path / "parent.yml",
        {
            "input": {"type": "yaml", "directory": ".", "filename": "units.yml", "index": "unit_id"},
            "cache": {
                "type": "yaml",
                "directory": ".",
                "filename": "parent_cache.yml",
                "index": "unit_id",
                "columns": ["_scratch"],
            },
            "compute": [{"field": "_scratch", "function": "identity"}],
            "output": {
                "type": "yaml",
                "directory": ".",
                "filename": "phrases.yml",
                "index": "phrase_id",
                "explode": {"field": "items", "index": "phrase_id", "inherit": ["unit_id"]},
            },
        },
    )
    _write_yaml(
        tmp_path / "child.yml",
        {
            "inherit": {
                "directory": ".",
                "filename": "parent.yml",
                "along": {"key": "unit_id"},
            },
            "output": {
                "type": "yaml",
                "directory": ".",
                "filename": "child_out.yml",
                "index": "phrase_id",
                "columns": ["score"],
            },
        },
    )

    parent_cache_before = (tmp_path / "parent_cache.yml").read_text(encoding="utf-8")
    child_iface = _load_iface(tmp_path, "child.yml")
    assert "cache" not in child_iface
    assert "compute" not in child_iface

    child_cdf = CustomDataFrame.from_flow(child_iface)
    child_cdf["transient_cache_col"] = "memo"
    child_cdf.set_index("p1")
    child_cdf.set_value_column(5, "score")
    child_cdf.save_cache_flows()
    child_cdf.save_flows()

    assert (tmp_path / "parent_cache.yml").read_text(encoding="utf-8") == parent_cache_before
    reloaded_child = CustomDataFrame.from_flow(_load_iface(tmp_path, "child.yml"))
    reloaded_child.set_index("p1")
    assert reloaded_child.get_value_column("score") == 5


@requires_pyarrow
def test_ignore_output_detaches_parent_pack_and_cache_on_save(tmp_path: Path):
    """Following the ignore: [output] hint never leaves parent pack or cache writable."""
    from lynguine.access import io

    _write_yaml(
        tmp_path / "docs.yml",
        [{"Name": "doc1", "title": "First"}, {"Name": "doc2", "title": "Second"}],
    )
    _write_yaml(
        tmp_path / "parent_cache.yml",
        [{"Name": "doc1", "units": [{"unit_id": "u1", "phrase": "keep"}]}],
    )
    io.write_data(
        pd.DataFrame({"Name": ["corpus"], "phrases": [["keep-pack"]]}),
        {
            "type": "parquet",
            "directory": ".",
            "base_directory": str(tmp_path),
            "filename": "records.parquet",
            "index": "Name",
        },
    )
    _write_yaml(
        tmp_path / "parent_pack.yml",
        {
            "input": {"type": "yaml", "directory": ".", "filename": "docs.yml", "index": "Name"},
            "cache": {
                "type": "yaml",
                "directory": ".",
                "filename": "parent_cache.yml",
                "index": "Name",
            },
            "output": {
                "type": "yaml",
                "directory": ".",
                "filename": "chunks.yml",
                "index": "unit_id",
                "explode": {"field": "units", "index": "unit_id"},
            },
            "pack": {
                "type": "parquet",
                "directory": ".",
                "filename": "records.parquet",
                "index": "Name",
                "pack": {"columns": {"phrases": "phrase"}, "index_value": "corpus"},
            },
        },
    )
    _write_yaml(
        tmp_path / "child_ignore_out.yml",
        {
            "inherit": {
                "directory": ".",
                "filename": "parent_pack.yml",
                "ignore": ["output"],
            },
            "output": {
                "type": "yaml",
                "directory": ".",
                "filename": "doc_notes.yml",
                "index": "Name",
                "columns": ["note"],
            },
        },
    )

    child_iface = _load_iface(tmp_path, "child_ignore_out.yml")
    assert "pack" not in child_iface
    assert "cache" not in child_iface
    assert "compute" not in child_iface

    child_cdf = CustomDataFrame.from_flow(child_iface)
    child_cdf.set_index("doc1")
    child_cdf.set_value_column("reviewed", "note")
    child_cdf.save_flows()

    pack_df, _ = io.read_data(
        {
            "type": "parquet",
            "directory": ".",
            "base_directory": str(tmp_path),
            "filename": "records.parquet",
            "index": "Name",
        }
    )
    assert list(pack_df.loc[0, "phrases"]) == ["keep-pack"]


def test_along_foreign_key_rejects_duplicate_parent_keys_many_to_one(tmp_path: Path):
    """Duplicate coarse keys in parent input raise MergeError under along: {key: <fk>}."""
    _write_yaml(
        tmp_path / "bad_units.yml",
        [
            {"unit_id": "u1", "doc_id": "first-d1"},
            {"unit_id": "u1", "doc_id": "duplicate-d1"},
        ],
    )
    _write_yaml(
        tmp_path / "phrases.yml",
        [{"phrase_id": "p1", "unit_id": "u1", "phrase": "hello"}],
    )
    _write_yaml(
        tmp_path / "parent.yml",
        {
            "input": {"type": "yaml", "directory": ".", "filename": "bad_units.yml", "index": "unit_id"},
            "output": {
                "type": "yaml",
                "directory": ".",
                "filename": "phrases.yml",
                "index": "phrase_id",
                "explode": {"field": "items", "index": "phrase_id"},
            },
        },
    )
    _write_yaml(
        tmp_path / "child.yml",
        {
            "inherit": {
                "directory": ".",
                "filename": "parent.yml",
                "along": {"key": "unit_id"},
            },
        },
    )

    iface = _load_iface(tmp_path, "child.yml")
    with pytest.raises(pd.errors.MergeError):
        CustomDataFrame.from_flow(iface)


def test_child_input_with_finer_grain_on_singleton_parent_raises(tmp_path: Path):
    """Declaring a finer child input on a singleton/coarse parent without ignore:[input] raises."""
    _write_yaml(
        tmp_path / "parent_singleton.yml",
        {
            "input": {"type": "yaml", "directory": ".", "filename": "phrases.yml", "index": "phrase_id"},
            "output": {
                "type": "parquet",
                "directory": ".",
                "filename": "codebook.parquet",
                "index": "Name",
                "select": "corpus",
            },
        },
    )
    _write_yaml(
        tmp_path / "child_mismatch.yml",
        {
            "inherit": {
                "directory": ".",
                "filename": "parent_singleton.yml",
                "along": "output",
            },
            "input": {
                "type": "yaml",
                "directory": ".",
                "filename": "phrases.yml",
                "index": "phrase_id",
            },
        },
    )

    with pytest.raises(ValueError, match="Child interface 'input' grain"):
        _load_iface(tmp_path, "child_mismatch.yml")

    # hstack child input with mismatched index also raises, whereas explicit foreign-key 'on:' is permitted.
    _write_yaml(
        tmp_path / "child_hstack_mismatch.yml",
        {
            "inherit": {
                "directory": ".",
                "filename": "parent_singleton.yml",
                "along": "output",
            },
            "input": {
                "type": "hstack",
                "index": "phrase_id",
                "specifications": [
                    {"type": "yaml", "directory": ".", "filename": "phrases.yml", "index": "phrase_id"}
                ],
            },
        },
    )
    with pytest.raises(ValueError, match="Child interface 'input' grain"):
        _load_iface(tmp_path, "child_hstack_mismatch.yml")

    _write_yaml(
        tmp_path / "child_fk_join.yml",
        {
            "inherit": {
                "directory": ".",
                "filename": "parent_singleton.yml",
                "along": "output",
            },
            "input": {
                "type": "yaml",
                "directory": ".",
                "filename": "extra_corpus.yml",
                "index": "Name",
                "on": "Name",
            },
        },
    )
    fk_iface = _load_iface(tmp_path, "child_fk_join.yml")
    assert fk_iface["input"]["type"] == "hstack"
    assert Interface._validate_child_input_grain(None, {}) is None



def test_along_foreign_key_casefold_many_to_one_and_reuse_compute(tmp_path: Path):
    """Casefolded foreign-key pullback enforces many_to_one; explicit reuse:'compute' keeps compute."""
    _write_yaml(
        tmp_path / "dup_units.yml",
        [
            {"unit_id": "U1", "doc_id": "d1"},
            {"unit_id": "U1", "doc_id": "d2"},
        ],
    )
    _write_yaml(
        tmp_path / "phrases.yml",
        [{"phrase_id": "p1", "unit_id": "u1", "phrase": "hi"}],
    )
    _write_yaml(
        tmp_path / "parent_cf.yml",
        {
            "input": {"type": "yaml", "directory": ".", "filename": "dup_units.yml", "index": "unit_id"},
            "compute": [{"field": "tag", "function": "identity"}],
            "output": {
                "type": "yaml",
                "directory": ".",
                "filename": "phrases.yml",
                "index": "phrase_id",
                "explode": {"field": "items", "index": "phrase_id"},
            },
        },
    )
    _write_yaml(
        tmp_path / "child_cf.yml",
        {
            "inherit": {
                "directory": ".",
                "filename": "parent_cf.yml",
                "along": {"key": "unit_id", "normalize": "casefold"},
                "reuse": "compute",
            },
        },
    )
    iface = _load_iface(tmp_path, "child_cf.yml")
    assert "compute" in iface
    with pytest.raises(pd.errors.MergeError):
        CustomDataFrame.from_flow(iface)



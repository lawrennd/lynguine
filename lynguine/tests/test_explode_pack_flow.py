"""Flow-level CIP-0014/0015 checks: from_flow write, next config load."""

from __future__ import annotations

import importlib.util
import gzip

import numpy as np
import pandas as pd
import pytest
import yaml

from lynguine.assess.data import CustomDataFrame
from lynguine.config.interface import Interface

requires_pyarrow = pytest.mark.skipif(
    importlib.util.find_spec("pyarrow") is None,
    reason="parquet tests need lynguine[parquet] (pyarrow)",
)


def _write_yaml(path, data):
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def _interface(directory, user_file, data):
    path = directory / user_file
    _write_yaml(path, data)
    return Interface.from_file(
        user_file=user_file,
        directory=str(directory),
        allowed_roots=[str(directory)],
    )


def _documents():
    return [
        {
            "Name": "doc-a",
            "filename": "a.pdf",
            "year": 2024,
            "units": [
                {"unit_id": "a-0", "text": "hello", "chunk_index": 0},
                {"unit_id": "a-1", "text": "world", "chunk_index": 1},
            ],
        },
        {
            "Name": "doc-b",
            "filename": "b.pdf",
            "year": 2025,
            "units": [
                {"unit_id": "b-0", "text": "later", "chunk_index": 0},
            ],
        },
    ]


def _phrases(include_missing=False):
    rows = [
        {
            "phrase_id": "p0",
            "phrase": "one",
            "embedding": [0.1, 0.2],
            "doc_id": "a",
        },
        {
            "phrase_id": "p1",
            "phrase": "two",
            "embedding": None if include_missing else [0.3, 0.4],
            "doc_id": "a",
        },
        {
            "phrase_id": "p2",
            "phrase": "three",
            "embedding": [0.5, 0.6],
            "doc_id": "b",
        },
    ]
    return rows


def test_explode_flow_writes_tall_table_next_config_loads(tmp_path):
    info = tmp_path / "info"
    info.mkdir()
    _write_yaml(info / "documents.yml", _documents())

    chunk_iface = _interface(
        tmp_path,
        "_chunk.yml",
        {
            "input": {
                "type": "yaml",
                "filename": "documents.yml",
                "directory": "info",
                "index": "Name",
            },
            "output": {
                "type": "yaml",
                "filename": "chunks.yml",
                "directory": "info",
                "index": "unit_id",
                "explode": {
                    "field": "units",
                    "inherit": ["Name", "filename", "year"],
                },
            },
        },
    )
    chunk = CustomDataFrame.from_flow(chunk_iface)
    chunk.save_flows()

    chunks_path = info / "chunks.yml"
    assert chunks_path.exists()
    written = yaml.safe_load(chunks_path.read_text(encoding="utf-8"))
    assert len(written) == 3
    assert {row["unit_id"] for row in written} == {"a-0", "a-1", "b-0"}
    world = next(row for row in written if row["unit_id"] == "a-1")
    assert world["Name"] == "doc-a"
    assert world["filename"] == "a.pdf"
    assert world["text"] == "world"
    assert "units" not in world

    next_iface = _interface(
        tmp_path,
        "_phrases.yml",
        {
            "input": {
                "type": "yaml",
                "filename": "chunks.yml",
                "directory": "info",
                "index": "unit_id",
            },
        },
    )
    loaded = CustomDataFrame.from_flow(next_iface)
    assert list(loaded.index) == ["a-0", "a-1", "b-0"]
    assert loaded.index.name == "unit_id"
    assert loaded.at["a-1", "Name"] == "doc-a"
    assert loaded.at["a-1", "text"] == "world"


def test_top_level_pack_one_corpus_row_and_missing_embeddings(tmp_path):
    info = tmp_path / "info"
    info.mkdir()
    _write_yaml(info / "phrases.yml", _phrases())

    pack_spec = {
        "type": "yaml",
        "filename": "records.yml",
        "directory": "info",
        "index": "Name",
        "pack": {
            "columns": {
                "phrases": "phrase",
                "embeddings": "embedding",
                "doc_ids": "doc_id",
            },
            "index_value": "corpus",
        },
    }
    packed_iface = _interface(
        tmp_path,
        "_pack.yml",
        {
            "input": {
                "type": "yaml",
                "filename": "phrases.yml",
                "directory": "info",
                "index": "phrase_id",
            },
            "pack": pack_spec,
        },
    )
    CustomDataFrame.from_flow(packed_iface).save_flows()

    records_path = info / "records.yml"
    written = yaml.safe_load(records_path.read_text(encoding="utf-8"))
    assert len(written) == 1
    row = written[0]
    assert row["Name"] == "corpus"
    assert row["phrases"] == ["one", "two", "three"]
    assert row["embeddings"][1] == [0.3, 0.4]
    assert len(row["phrases"]) == len(row["embeddings"]) == len(row["doc_ids"])

    next_iface = _interface(
        tmp_path,
        "_grain.yml",
        {
            "input": {
                "type": "yaml",
                "filename": "records.yml",
                "directory": "info",
                "index": "Name",
            },
        },
    )
    grain = CustomDataFrame.from_flow(next_iface)
    assert list(grain.index) == ["corpus"]
    assert list(grain.at["corpus", "phrases"]) == ["one", "two", "three"]

    missing_dir = tmp_path / "missing"
    missing_info = missing_dir / "info"
    missing_info.mkdir(parents=True)
    _write_yaml(missing_info / "phrases.yml", _phrases(include_missing=True))

    abort_iface = _interface(
        missing_dir,
        "_pack.yml",
        {
            "input": {
                "type": "yaml",
                "filename": "phrases.yml",
                "directory": "info",
                "index": "phrase_id",
            },
            "pack": dict(pack_spec),
        },
    )
    with pytest.raises(ValueError, match="missing embedding"):
        CustomDataFrame.from_flow(abort_iface).save_flows()
    assert not (missing_info / "records.yml").exists()

    drop_spec = dict(pack_spec)
    drop_spec["pack"] = dict(pack_spec["pack"], drop_incomplete=True)
    drop_iface = _interface(
        missing_dir,
        "_pack_drop.yml",
        {
            "input": {
                "type": "yaml",
                "filename": "phrases.yml",
                "directory": "info",
                "index": "phrase_id",
            },
            "pack": drop_spec,
        },
    )
    CustomDataFrame.from_flow(drop_iface).save_flows()
    dropped = yaml.safe_load((missing_info / "records.yml").read_text(encoding="utf-8"))
    assert dropped[0]["phrases"] == ["one", "three"]
    assert len(dropped[0]["embeddings"]) == 2


def test_yml_gz_round_trip_and_gzip_yml_fails(tmp_path):
    info = tmp_path / "info"
    info.mkdir()
    _write_yaml(info / "phrases.yml", _phrases())

    gz_iface = _interface(
        tmp_path,
        "_gz.yml",
        {
            "input": {
                "type": "yaml",
                "filename": "phrases.yml",
                "directory": "info",
                "index": "phrase_id",
            },
            "output": {
                "type": "yaml",
                "filename": "phrases.yml.gz",
                "directory": "info",
                "index": "phrase_id",
                "columns": ["phrase", "embedding", "doc_id"],
            },
        },
    )
    cdf = CustomDataFrame.from_flow(gz_iface)
    # Copy tall columns onto output so gzip write is the phrase table.
    for col in ["phrase", "embedding", "doc_id"]:
        cdf._d["output"][col] = cdf._d["input"][col]
    cdf.save_flows()

    gz_path = info / "phrases.yml.gz"
    assert gz_path.exists()
    with gzip.open(gz_path, "rt", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    assert len(raw) == 3

    load_gz = _interface(
        tmp_path,
        "_load_gz.yml",
        {
            "input": {
                "type": "yaml",
                "filename": "phrases.yml.gz",
                "directory": "info",
                "index": "phrase_id",
            },
        },
    )
    loaded = CustomDataFrame.from_flow(load_gz)
    assert list(loaded["phrase"]) == ["one", "two", "three"]

    fake_yml = info / "compressed.yml"
    with gzip.open(fake_yml, "wt", encoding="utf-8") as fh:
        yaml.safe_dump(_phrases(), fh)
    bad_iface = _interface(
        tmp_path,
        "_bad_gz.yml",
        {
            "input": {
                "type": "yaml",
                "filename": "compressed.yml",
                "directory": "info",
                "index": "phrase_id",
            },
        },
    )
    with pytest.raises(ValueError, match="does not end in .gz"):
        CustomDataFrame.from_flow(bad_iface)


def test_write_pack_store_skips_when_pack_absent_or_non_mapping_interface():
    cdf = CustomDataFrame(
        pd.DataFrame({"phrase": ["one"]}),
        colspecs={"input": ["phrase"]},
    )
    cdf.interface = {"input": {"type": "yaml"}}
    assert cdf._write_pack_store() is False
    cdf._interface = object()
    assert cdf._write_pack_store() is False


def test_pack_source_partition_and_error_paths(tmp_path):
    phrases = pd.DataFrame(
        {
            "phrase": ["one", "two"],
            "embedding": [[0.1], [0.2]],
        },
        index=pd.Index(["p0", "p1"], name="phrase_id"),
    )
    cdf = CustomDataFrame(phrases, colspecs={"input": ["phrase", "embedding"]})
    cdf.interface = {
        "base_directory": str(tmp_path),
        "pack": {
            "type": "yaml",
            "filename": "from_input.yml",
            "directory": str(tmp_path),
            "index": "Name",
            "source": "input",
            "pack": {
                "columns": {"phrases": "phrase", "embeddings": "embedding"},
                "index_value": "corpus",
            },
        },
    }
    assert cdf._write_pack_store() is True
    written = yaml.safe_load((tmp_path / "from_input.yml").read_text(encoding="utf-8"))
    assert written[0]["phrases"] == ["one", "two"]

    cdf.interface["pack"]["source"] = "output"
    with pytest.raises(ValueError, match="is not loaded"):
        cdf._write_pack_store()

    cdf.interface["pack"] = "not-a-mapping"
    with pytest.raises(ValueError, match="must be a mapping"):
        cdf._write_pack_store()

    cdf.interface["pack"] = {
        "type": "yaml",
        "filename": "bad.yml",
        "directory": str(tmp_path),
    }
    with pytest.raises(ValueError, match="nested pack"):
        cdf._write_pack_store()

    empty = CustomDataFrame(pd.DataFrame({"x": []}), colspecs={"input": ["x"]})
    empty.interface = {
        "base_directory": str(tmp_path),
        "pack": {
            "type": "yaml",
            "filename": "empty.yml",
            "directory": str(tmp_path),
            "pack": {"columns": {"xs": "x"}},
        },
    }
    assert empty._write_pack_store() is True
    written = yaml.safe_load((tmp_path / "empty.yml").read_text(encoding="utf-8"))
    assert written[0]["xs"] == []


def test_write_pack_store_explodes_output_then_packs(tmp_path):
    chunks = pd.DataFrame(
        {
            "filename": ["a.pdf"],
            "extraction_phrases": [[
                {
                    "phrase_id": "p0",
                    "phrase": "one",
                    "embedding": [0.1],
                    "doc_id": "a.pdf",
                },
                {
                    "phrase_id": "p1",
                    "phrase": "two",
                    "embedding": [0.2],
                    "doc_id": "a.pdf",
                },
            ]],
        },
        index=pd.Index(["c0"], name="unit_id"),
    )
    cdf = CustomDataFrame(
        chunks, colspecs={"input": ["filename", "extraction_phrases"]}
    )
    cdf.interface = {
        "base_directory": str(tmp_path),
        "output": {
            "type": "yaml",
            "filename": "phrases.yml",
            "directory": str(tmp_path),
            "index": "phrase_id",
            "explode": {"field": "extraction_phrases", "inherit": ["filename"]},
        },
        "pack": {
            "type": "yaml",
            "filename": "records.yml",
            "directory": str(tmp_path),
            "index": "Name",
            "pack": {
                "columns": {
                    "phrases": "phrase",
                    "embeddings": "embedding",
                    "doc_ids": "doc_id",
                },
                "index_value": "corpus",
            },
        },
    }
    assert cdf._write_pack_store() is True
    written = yaml.safe_load((tmp_path / "records.yml").read_text(encoding="utf-8"))
    assert written[0]["phrases"] == ["one", "two"]
    assert written[0]["doc_ids"] == ["a.pdf", "a.pdf"]


def _extract_only_pack_cdf(tmp_path):
    chunks = pd.DataFrame(
        {
            "filename": ["a.pdf"],
            "extraction_phrases": [[
                {"phrase_id": "p0", "phrase": "one", "doc_id": "a.pdf"},
            ]],
        },
        index=pd.Index(["c0"], name="unit_id"),
    )
    cdf = CustomDataFrame(
        chunks, colspecs={"input": ["filename", "extraction_phrases"]}
    )
    cdf.interface = {
        "base_directory": str(tmp_path),
        "output": {
            "type": "yaml",
            "filename": "phrases.yml",
            "directory": str(tmp_path),
            "index": "phrase_id",
            "explode": {"field": "extraction_phrases", "inherit": ["filename"]},
        },
        "pack": {
            "type": "yaml",
            "filename": "records.yml",
            "directory": str(tmp_path),
            "index": "Name",
            "pack": {
                "columns": {
                    "phrases": "phrase",
                    "embeddings": "embedding",
                    "doc_ids": "doc_id",
                },
                "index_value": "corpus",
                "drop_incomplete": True,
            },
        },
    }
    return cdf


def test_write_pack_store_keeps_existing_when_extract_only(tmp_path):
    existing = tmp_path / "records.yml"
    existing.write_text(
        yaml.safe_dump(
            [{"Name": "corpus", "phrases": ["old"], "embeddings": [[0.1]]}],
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    cdf = _extract_only_pack_cdf(tmp_path)
    assert cdf._write_pack_store() is True
    written = yaml.safe_load(existing.read_text(encoding="utf-8"))
    assert written[0]["phrases"] == ["old"]


def test_write_pack_store_extract_only_writes_empty_when_absent(tmp_path):
    cdf = _extract_only_pack_cdf(tmp_path)
    assert cdf._write_pack_store() is True
    written = yaml.safe_load((tmp_path / "records.yml").read_text(encoding="utf-8"))
    assert written[0]["phrases"] == []
    assert written[0]["embeddings"] == []


def test_explode_output_for_pack_merges_embedding_from_output():
    chunks = pd.DataFrame(
        {
            "filename": ["a.pdf"],
            "extraction_phrases": [[
                {"phrase_id": "p0", "phrase": "one", "doc_id": "a.pdf"},
            ]],
        },
        index=pd.Index(["c0"], name="unit_id"),
    )
    cdf = CustomDataFrame(
        chunks, colspecs={"input": ["filename", "extraction_phrases"]}
    )
    cdf._d["output"] = pd.DataFrame(
        {"phrase": ["one"], "embedding": [[0.5, 0.6]]},
        index=pd.Index(["p0"], name="phrase_id"),
    )
    cdf._colspecs["output"] = ["phrase", "embedding"]
    cdf.interface = {
        "output": {
            "index": "phrase_id",
            "explode": {"field": "extraction_phrases", "inherit": ["filename"]},
        }
    }
    tall = cdf._explode_output_for_pack(cdf._explode_source_frame())
    assert tall.loc["p0", "embedding"] == [0.5, 0.6]
    assert tall.loc["p0", "phrase"] == "one"


def test_save_flows_writes_cache_parameters_and_empty_pack(tmp_path):
    chunks = pd.DataFrame(
        {
            "filename": ["a.pdf"],
            "extraction_phrases": [[]],
            "phrase_kinds": ["benefit"],
        },
        index=pd.Index(["c0"], name="unit_id"),
    )
    cdf = CustomDataFrame(
        chunks,
        colspecs={
            "input": ["filename"],
            "cache": ["extraction_phrases"],
            "parameters": ["phrase_kinds"],
        },
    )
    cdf._d["parameters"] = pd.Series(
        {"phrase_kinds": "concern, benefit", "embed_pca_dim": None}
    )
    cdf._d["output"] = pd.DataFrame(index=pd.Index(["c0"], name="unit_id"))
    cdf._colspecs["output"] = []
    cdf.interface = {
        "base_directory": str(tmp_path),
        "parameters": {
            "type": "yaml",
            "filename": "parameters.yml",
            "directory": str(tmp_path),
            "index": "index",
            "select": "dialogue-v1",
        },
        "cache": {
            "type": "yaml",
            "filename": "_extract_cache.yml.gz",
            "directory": str(tmp_path),
            "index": "unit_id",
            "compress": "gzip",
        },
        "output": {
            "type": "yaml",
            "filename": "phrases.yml",
            "directory": str(tmp_path),
            "index": "phrase_id",
            "explode": {
                "field": "extraction_phrases",
                "inherit": ["filename"],
            },
        },
        "pack": {
            "type": "yaml",
            "filename": "records.yml",
            "directory": str(tmp_path),
            "index": "Name",
            "pack": {
                "columns": {
                    "phrases": "phrase",
                    "embeddings": "embedding",
                    "doc_ids": "doc_id",
                },
                "index_value": "corpus",
            },
        },
    }
    cdf.save_flows()
    assert not (tmp_path / "constants.yml").exists()
    parameters = yaml.safe_load((tmp_path / "parameters.yml").read_text(encoding="utf-8"))
    assert parameters[0]["phrase_kinds"] == "concern, benefit"
    assert parameters[0]["index"] == "dialogue-v1"
    assert parameters[0]["embed_pca_dim"] is None
    records = yaml.safe_load((tmp_path / "records.yml").read_text(encoding="utf-8"))
    assert records[0]["phrases"] == []
    assert (tmp_path / "_extract_cache.yml.gz").exists()


def test_save_flows_keeps_vectors_in_pack_not_yaml(tmp_path):
    """Phrase YAML is text-only; pack still receives in-memory embeddings."""
    phrases = [
        {
            "phrase_id": "p0",
            "phrase": "one",
            "kind": "benefit",
            "doc_id": "a.pdf",
            "embedding": [0.1, 0.2],
        }
    ]
    chunks = pd.DataFrame(
        {
            "filename": ["a.pdf"],
            "extraction_phrases": [phrases],
        },
        index=pd.Index(["c0"], name="unit_id"),
    )
    cdf = CustomDataFrame(
        chunks,
        colspecs={
            "input": ["filename"],
            "cache": ["extraction_phrases"],
        },
    )
    cdf._d["output"] = pd.DataFrame(index=pd.Index(["c0"], name="unit_id"))
    cdf._colspecs["output"] = []
    cdf.interface = {
        "base_directory": str(tmp_path),
        "cache": {
            "type": "yaml",
            "filename": "_extract_cache.yml",
            "directory": str(tmp_path),
            "index": "unit_id",
            "omit_nested_keys": {"extraction_phrases": ["embedding"]},
        },
        "output": {
            "type": "yaml",
            "filename": "phrases.yml",
            "directory": str(tmp_path),
            "index": "phrase_id",
            "explode": {
                "field": "extraction_phrases",
                "inherit": ["filename"],
            },
            "omit_columns": ["embedding"],
        },
        "pack": {
            "type": "yaml",
            "filename": "records.yml",
            "directory": str(tmp_path),
            "index": "Name",
            "pack": {
                "columns": {
                    "phrases": "phrase",
                    "embeddings": "embedding",
                    "doc_ids": "doc_id",
                },
                "index_value": "corpus",
            },
        },
    }
    cdf.save_flows()
    cached = yaml.safe_load((tmp_path / "_extract_cache.yml").read_text(encoding="utf-8"))
    assert "embedding" not in cached[0]["extraction_phrases"][0]
    assert cdf._d["cache"].iloc[0]["extraction_phrases"][0]["embedding"] == [0.1, 0.2]
    written = yaml.safe_load((tmp_path / "phrases.yml").read_text(encoding="utf-8"))
    assert "embedding" not in written[0]
    assert written[0]["phrase"] == "one"
    records = yaml.safe_load((tmp_path / "records.yml").read_text(encoding="utf-8"))
    assert records[0]["phrases"] == ["one"]
    assert records[0]["embeddings"] == [[0.1, 0.2]]


def test_parent_grain_skips_duplicate_columns_and_empty_partitions():
    cdf = CustomDataFrame(
        pd.DataFrame({"phrase": ["one"], "shared": [1]}, index=["p0"]),
        colspecs={"input": ["phrase", "shared"]},
    )
    cdf._d["cache"] = pd.DataFrame(
        {"shared": [9], "extra": ["keep"]}, index=["p0"]
    )
    cdf._colspecs["cache"] = ["shared", "extra"]
    cdf._d["output"] = pd.DataFrame(index=["p0"])
    combined = cdf._parent_grain_frame()
    assert list(combined.columns) == ["phrase", "shared", "extra"]
    assert combined.loc["p0", "shared"] == 1
    assert combined.loc["p0", "extra"] == "keep"

    vacant = CustomDataFrame(pd.DataFrame(), colspecs={"input": []})
    assert vacant._parent_grain_frame().empty


def test_to_flow_explodes_parent_grain(tmp_path):
    docs = pd.DataFrame(
        {
            "filename": ["a.pdf"],
            "units": [[{"unit_id": "a-0", "text": "hello"}]],
        },
        index=pd.Index(["doc-a"], name="Name"),
    )
    cdf = CustomDataFrame(docs, colspecs={"input": ["filename", "units"]})
    cdf._d["output"] = pd.DataFrame(index=docs.index)
    cdf._colspecs["output"] = []
    interface = {
        "output": {
            "type": "yaml",
            "filename": "chunks.yml",
            "directory": str(tmp_path),
            "index": "unit_id",
            "explode": {"field": "units", "inherit": ["Name", "filename"]},
        }
    }
    cdf.interface = interface
    cdf.to_flow(interface)
    written = yaml.safe_load((tmp_path / "chunks.yml").read_text(encoding="utf-8"))
    assert written[0]["unit_id"] == "a-0"
    assert written[0]["filename"] == "a.pdf"


def test_explode_ignores_tall_output_partition(tmp_path):
    """Previous phrases.yml must not join onto chunks before explode."""
    chunks = pd.DataFrame(
        {
            "filename": ["a.pdf"],
            "extraction_phrases": [
                [{"phrase_id": "p-new", "phrase": "fresh", "kind": "benefit"}]
            ],
        },
        index=pd.Index(["c0"], name="unit_id"),
    )
    cdf = CustomDataFrame(
        chunks[["filename"]],
        colspecs={"input": ["filename"]},
    )
    cdf._d["cache"] = chunks[["extraction_phrases"]]
    cdf._colspecs["cache"] = ["extraction_phrases"]
    cdf._d["output"] = pd.DataFrame(
        {
            "phrase": ["stale"],
            "embedding": [[0.1]],
            "doc_id": ["old.pdf"],
        },
        index=pd.Index(["old-p0"], name="phrase_id"),
    )
    cdf._colspecs["output"] = ["phrase", "embedding", "doc_id"]
    cdf.interface = {
        "output": {
            "type": "yaml",
            "filename": "phrases.yml",
            "directory": str(tmp_path),
            "index": "phrase_id",
            "explode": {
                "field": "extraction_phrases",
                "inherit": ["unit_id", "filename"],
            },
        }
    }
    cdf.to_flow(cdf.interface)
    written = yaml.safe_load((tmp_path / "phrases.yml").read_text(encoding="utf-8"))
    assert len(written) == 1
    assert written[0]["phrase"] == "fresh"
    assert written[0]["filename"] == "a.pdf"
    assert written[0]["unit_id"] == "c0"


def test_write_frame_for_store_keeps_output_when_parent_grain_empty():
    cdf = CustomDataFrame(
        pd.DataFrame({"score": [1]}, index=["a"]),
        colspecs={"output": ["score"]},
    )
    cdf._d["input"] = pd.DataFrame()
    details = {"type": "yaml", "index": "Name", "explode": {"field": "units"}}
    frame = cdf._write_frame_for_store("output", cdf._d["output"], details)
    assert "score" in frame.columns


def test_write_frame_for_store_pack_joins_parent_grain():
    cdf = CustomDataFrame(
        pd.DataFrame({"phrase": ["one"]}, index=["p0"]),
        colspecs={"input": ["phrase"]},
    )
    cdf._d["output"] = pd.DataFrame({"embedding": [[0.1]]}, index=["p0"])
    cdf._colspecs["output"] = ["embedding"]
    details = {
        "type": "yaml",
        "index": "Name",
        "pack": {"columns": {"phrases": "phrase", "embeddings": "embedding"}},
    }
    frame = cdf._write_frame_for_store("output", cdf._d["output"], details)
    assert "phrase" in frame.columns
    assert "embedding" in frame.columns

    vacant = CustomDataFrame(
        pd.DataFrame({"score": [1]}, index=["a"]),
        colspecs={"output": ["score"]},
    )
    vacant._d["input"] = pd.DataFrame()
    kept = vacant._write_frame_for_store(
        "output",
        vacant._d["output"],
        {"pack": {"columns": {"scores": "score"}}},
    )
    assert "score" in kept.columns


def test_join_partitions_skips_series_and_parameter_stores():
    cdf = CustomDataFrame(
        pd.DataFrame({"phrase": ["one"]}, index=["p0"]),
        colspecs={"input": ["phrase"]},
    )
    cdf._d["series"] = pd.DataFrame({"secret": [99]}, index=["p0"])
    cdf._colspecs["series"] = ["secret"]
    cdf._d["parameters"] = pd.Series({"k": 1})
    combined = cdf._join_partitions(("input", "series", "parameters", "cache"))
    assert list(combined.columns) == ["phrase"]
    assert "secret" not in combined.columns


def test_parameter_series_for_write_select_name_default_and_nan():
    cdf = CustomDataFrame(
        pd.DataFrame({"x": [1]}, index=["r0"]),
        colspecs={"input": ["x"]},
    )
    named = pd.Series({"model": "x", "pca_dim": np.nan})
    named.name = "from-name"
    from_name = cdf._parameter_series_for_write(named, {"index": "index"})
    assert from_name.index[0] == "from-name"
    assert from_name.iloc[0]["pca_dim"] is None
    assert from_name.iloc[0]["model"] == "x"

    selected = cdf._parameter_series_for_write(
        named, {"index": "index", "select": "dialogue-v1"}
    )
    assert selected.index[0] == "dialogue-v1"
    assert selected.iloc[0]["index"] == "dialogue-v1"

    unnamed = pd.Series({"model": "x"})
    defaulted = cdf._parameter_series_for_write(unnamed, {"index": "index"})
    assert defaulted.index[0] == "default"

    already = pd.Series({"index": "keep-me", "model": "x"})
    skipped = cdf._parameter_series_for_write(
        already, {"index": "index", "select": "sel"}
    )
    assert list(skipped.columns).count("index") == 1
    assert skipped.iloc[0]["index"] == "keep-me"
    assert skipped.index[0] == "sel"


def test_explode_output_for_pack_guard_branches(caplog):
    cdf = CustomDataFrame(
        pd.DataFrame({"filename": ["a.pdf"]}, index=["c0"]),
        colspecs={"input": ["filename"]},
    )
    parent = pd.DataFrame(
        {
            "filename": ["a.pdf"],
            "extraction_phrases": [[{"phrase_id": "p0", "phrase": "one"}]],
        }
    )
    cdf._interface = object()
    assert cdf._explode_output_for_pack(parent) is parent

    cdf.interface = {"output": {"type": "yaml"}}
    assert cdf._explode_output_for_pack(parent) is parent

    cdf.interface = {"output": {"explode": "units"}}
    with pytest.raises(ValueError, match='mapping with "field"'):
        cdf._explode_output_for_pack(parent)

    cdf.interface = {
        "output": {
            "index": "phrase_id",
            "explode": {"field": "extraction_phrases"},
        }
    }
    assert cdf._explode_output_for_pack(None).empty
    assert cdf._explode_output_for_pack(pd.DataFrame()).empty

    with caplog.at_level("WARNING"):
        missing = cdf._explode_output_for_pack(pd.DataFrame({"filename": ["a.pdf"]}))
    assert missing.empty
    assert "pack explode field" in caplog.text

    class _Wrap:
        def to_pandas(self):
            return parent

    tall = cdf._explode_output_for_pack(_Wrap())
    assert list(tall.index) == ["p0"]
    assert tall.loc["p0", "phrase"] == "one"


def test_write_pack_store_none_frame_writes_empty_arrays(tmp_path, monkeypatch):
    cdf = CustomDataFrame(
        pd.DataFrame({"x": [1]}, index=["r0"]),
        colspecs={"input": ["x"]},
    )
    cdf.interface = {
        "base_directory": str(tmp_path),
        "pack": {
            "type": "yaml",
            "filename": "records.yml",
            "directory": str(tmp_path),
            "index": "Name",
            "pack": {"columns": {"xs": "x"}, "index_value": "corpus"},
        },
    }
    monkeypatch.setattr(cdf, "_explode_output_for_pack", lambda frame: None)
    monkeypatch.setattr(cdf, "_explode_source_frame", lambda: pd.DataFrame())
    assert cdf._write_pack_store() is True
    written = yaml.safe_load((tmp_path / "records.yml").read_text(encoding="utf-8"))
    assert written[0]["xs"] == []


def test_save_flows_skips_input_types_and_null_details(tmp_path):
    cdf = CustomDataFrame(
        pd.DataFrame({"filename": ["a.pdf"]}, index=["c0"]),
        colspecs={"input": ["filename"]},
    )
    cdf._d["constants"] = pd.Series({"model": "x"})
    cdf._d["cache"] = pd.DataFrame({"tmp": [1]}, index=["c0"])
    cdf._colspecs["cache"] = ["tmp"]
    cdf._d["output"] = pd.DataFrame({"score": [1]}, index=["c0"])
    cdf._colspecs["output"] = ["score"]
    cdf.interface = {
        "base_directory": str(tmp_path),
        "constants": {
            "type": "yaml",
            "filename": "constants.yml",
            "directory": str(tmp_path),
            "index": "index",
        },
        "cache": None,
        "output": {
            "type": "yaml",
            "filename": "scores.yml",
            "directory": str(tmp_path),
            "index": "Name",
        },
    }
    cdf.save_flows()
    assert not (tmp_path / "constants.yml").exists()
    assert not (tmp_path / "_extract_cache.yml.gz").exists()
    scores = yaml.safe_load((tmp_path / "scores.yml").read_text(encoding="utf-8"))
    assert scores[0]["score"] == 1


def test_to_flow_non_dict_output_details_does_not_raise():
    cdf = CustomDataFrame(
        pd.DataFrame({"score": [1]}, index=["a"]),
        colspecs={"output": ["score"]},
    )
    cdf.to_flow({"output": "not-a-mapping"})


def test_write_frame_for_store_skips_non_mapping_explode():
    cdf = CustomDataFrame(
        pd.DataFrame({"score": [1]}, index=["a"]),
        colspecs={"output": ["score"]},
    )
    details = {"type": "yaml", "index": "Name", "explode": "units"}
    frame = cdf._write_frame_for_store("output", cdf._d["output"], details)
    assert "score" in frame.columns
    assert details["explode"] == "units"


def test_merge_output_columns_guard_branches():
    cdf = CustomDataFrame(
        pd.DataFrame({"filename": ["a.pdf"]}, index=["c0"]),
        colspecs={"input": ["filename"]},
    )
    assert cdf._merge_output_columns(None) is None
    assert cdf._merge_output_columns("not-a-frame") == "not-a-frame"
    assert cdf._merge_output_columns(pd.DataFrame()).empty

    tall = pd.DataFrame({"phrase": ["one"]}, index=pd.Index(["p0"], name="phrase_id"))
    assert cdf._merge_output_columns(tall) is tall

    cdf._d["output"] = pd.DataFrame()
    assert cdf._merge_output_columns(tall) is tall

    cdf._d["output"] = pd.DataFrame(
        {"phrase": ["one"]}, index=pd.Index(["p0"], name="phrase_id")
    )
    assert "embedding" not in cdf._merge_output_columns(tall).columns

    cdf._d["output"] = pd.DataFrame(
        {"embedding": [None]}, index=pd.Index(["p0"], name="phrase_id")
    )
    skipped = cdf._merge_output_columns(tall)
    assert "embedding" not in skipped.columns

    class _Wrap:
        def to_pandas(self):
            return pd.DataFrame(
                {"embedding": [[0.5]]},
                index=pd.Index(["p0"], name="phrase_id"),
            )

    cdf._d["output"] = _Wrap()
    merged = cdf._merge_output_columns(tall)
    assert merged.loc["p0", "embedding"] == [0.5]


def test_pack_has_complete_rows_guard_branches():
    cdf = CustomDataFrame(
        pd.DataFrame({"x": [1]}, index=["r0"]),
        colspecs={"input": ["x"]},
    )
    spec = {"columns": {"phrases": "phrase", "embeddings": "embedding"}}
    assert cdf._pack_has_complete_rows(None, spec) is False
    assert cdf._pack_has_complete_rows("not-a-frame", spec) is False
    assert cdf._pack_has_complete_rows(pd.DataFrame(), spec) is False
    phrases = pd.DataFrame({"phrase": ["one"]})
    assert cdf._pack_has_complete_rows(
        phrases, {"columns": {"phrases": "phrase"}}
    ) is True
    assert cdf._pack_has_complete_rows(phrases, spec) is False
    assert cdf._pack_has_complete_rows(
        pd.DataFrame({"embedding": [[0.1]]}), spec
    ) is True
    assert cdf._pack_has_complete_rows(
        pd.DataFrame({"embedding": [None]}), spec
    ) is False
    assert cdf._pack_has_complete_rows(phrases, {"columns": None}) is True


def _unit_grain_pack_cdf(tmp_path, extraction_phrases):
    """Unit-grain output holding phrase lists; the pack declares the explode."""
    cdf = CustomDataFrame(
        pd.DataFrame(
            {"filename": ["a.pdf", "b.pdf"]},
            index=pd.Index(["u0", "u1"], name="unit_id"),
        ),
        colspecs={"input": ["filename"]},
    )
    cdf._d["output"] = pd.DataFrame(
        {"extraction_phrases": extraction_phrases},
        index=pd.Index(["u0", "u1"], name="unit_id"),
    )
    cdf.interface = {
        "base_directory": str(tmp_path),
        "output": {
            "type": "parquet",
            "filename": "embeds.parquet",
            "directory": str(tmp_path),
            "index": "unit_id",
        },
        "pack": {
            "type": "yaml",
            "filename": "records.yml",
            "directory": str(tmp_path),
            "index": "Name",
            "explode": {
                "field": "extraction_phrases",
                "inherit": ["unit_id", "filename"],
                "index": "phrase_id",
            },
            "pack": {
                "drop_incomplete": True,
                "columns": {
                    "phrases": "phrase",
                    "embeddings": "embedding",
                    "unit_ids": "unit_id",
                    "phrase_ids": "phrase_id",
                },
                "index_value": "corpus",
            },
        },
    }
    return cdf


def test_pack_explode_reads_unit_grain_output(tmp_path):
    """A pack-level explode packs phrase lists kept on a parent-grain output."""
    cdf = _unit_grain_pack_cdf(
        tmp_path,
        [
            [
                {"phrase_id": "u0:concern:0", "phrase": "one", "embedding": [0.1]},
                {"phrase_id": "u0:benefit:0", "phrase": "two", "embedding": None},
            ],
            [{"phrase_id": "u1:concern:0", "phrase": "three", "embedding": [0.3]}],
        ],
    )
    assert cdf._write_pack_store() is True
    written = yaml.safe_load((tmp_path / "records.yml").read_text(encoding="utf-8"))
    assert written[0]["phrases"] == ["one", "three"]
    assert written[0]["unit_ids"] == ["u0", "u1"]
    assert written[0]["phrase_ids"] == ["u0:concern:0", "u1:concern:0"]
    assert "explode" in cdf.interface["pack"]


def test_pack_explode_keeps_existing_pack_when_nothing_embedded(tmp_path):
    cdf = _unit_grain_pack_cdf(
        tmp_path,
        [[{"phrase_id": "u0:concern:0", "phrase": "one"}], []],
    )
    existing = tmp_path / "records.yml"
    existing.write_text("- Name: corpus\n  phrases: [kept]\n", encoding="utf-8")
    assert cdf._write_pack_store() is True
    assert "kept" in existing.read_text(encoding="utf-8")


def test_pack_explode_and_source_are_exclusive(tmp_path):
    cdf = _unit_grain_pack_cdf(tmp_path, [[], []])
    cdf.interface["pack"]["source"] = "output"
    with pytest.raises(ValueError, match="not both"):
        cdf._write_pack_store()


@requires_pyarrow
def test_parquet_round_trips_embedded_phrase_dicts(tmp_path):
    """Vectors nested in phrase dicts read back as Python lists, not ndarrays."""
    from lynguine.access import io

    details = {
        "type": "parquet",
        "filename": "embeds.parquet",
        "directory": str(tmp_path),
        "index": "unit_id",
    }
    frame = pd.DataFrame(
        {
            "extraction_phrases": [
                [{"phrase_id": "u0:concern:0", "phrase": "one", "embedding": [0.5, 0.25]}],
                [],
            ]
        },
        index=pd.Index(["u0", "u1"], name="unit_id"),
    )
    io.write_data(frame, details)
    back = io.read_data(details)
    back = back[0] if isinstance(back, tuple) else back
    phrases = back["extraction_phrases"].tolist()
    assert phrases[1] == []
    item = phrases[0][0]
    assert type(item["embedding"]) is list
    assert item["embedding"] == [0.5, 0.25]
    assert all(type(x) is float for x in item["embedding"])


@requires_pyarrow
def test_output_explode_drop_incomplete_and_skip_child_grain_reload(tmp_path):
    """output.explode supports drop_incomplete and skips loading child-grain output on reload."""
    from lynguine.access import io

    info = tmp_path / "info"
    info.mkdir()
    _write_yaml(
        info / "extracts.yml",
        [
            {"unit_id": "u0", "doc_id": "d0", "filename": "a.pdf"},
            {"unit_id": "u1", "doc_id": "d1", "filename": "b.pdf"},
        ],
    )
    _write_yaml(
        info / "embed_cache.yml",
        [
            {
                "unit_id": "u0",
                "extraction_phrases": [
                    {
                        "phrase_id": "u0:concern:0",
                        "phrase": "complete",
                        "embedding": [0.1, 0.2],
                    }
                ],
            },
            {
                "unit_id": "u1",
                "extraction_phrases": [
                    {
                        "phrase_id": "u1:concern:0",
                        "phrase": "incomplete",
                        "embedding": None,
                    }
                ],
            },
        ],
    )
    embed_spec = {
        "input": {
            "type": "yaml",
            "filename": "extracts.yml",
            "directory": "info",
            "index": "unit_id",
        },
        "cache": {
            "type": "yaml",
            "filename": "embed_cache.yml",
            "directory": "info",
            "index": "unit_id",
        },
        "output": {
            "type": "parquet",
            "filename": "phrases.parquet",
            "directory": "info",
            "index": "phrase_id",
            "explode": {
                "field": "extraction_phrases",
                "index": "phrase_id",
                "drop_incomplete": True,
                "inherit": ["unit_id", "doc_id", "filename"],
            },
        },
    }
    cdf = CustomDataFrame.from_flow(_interface(tmp_path, "_embed.yml", embed_spec))
    cdf.save_flows()

    phrases_df = CustomDataFrame.from_flow(
        _interface(
            tmp_path,
            "_read_phrases.yml",
            {
                "input": {
                    "type": "parquet",
                    "filename": "phrases.parquet",
                    "directory": "info",
                    "index": "phrase_id",
                }
            },
        )
    )
    assert list(phrases_df.index) == ["u0:concern:0"]
    assert phrases_df.at["u0:concern:0", "phrase"] == "complete"

    # Reloading _embed.yml when phrases.parquet exists skips reading child-grain output into cdf._d["output"].
    reloaded = CustomDataFrame.from_flow(_interface(tmp_path, "_embed.yml", embed_spec))
    assert list(reloaded.index) == ["u0", "u1"]
    assert list(reloaded._d["output"].columns) == []

    # If cache has no complete embeddings yet, save_flows preserves the existing phrases.parquet.
    reloaded.set_index("u0")
    reloaded.set_value_column(
        [{"phrase_id": "u0:concern:0", "phrase": "complete", "embedding": None}],
        "extraction_phrases",
    )
    reloaded.save_flows()
    kept_df = CustomDataFrame.from_flow(
        _interface(
            tmp_path,
            "_read_phrases.yml",
            {
                "input": {
                    "type": "parquet",
                    "filename": "phrases.parquet",
                    "directory": "info",
                    "index": "phrase_id",
                }
            },
        )
    )
    assert list(kept_df.index) == ["u0:concern:0"]


@requires_pyarrow
def test_parquet_write_options_skips_dict_and_stats_for_struct_nested_floats():
    """Struct-nested float lists (unit-grain embed caches) skip dictionary/stat pages."""
    import pyarrow as pa
    from lynguine.access.io import _parquet_write_options

    table = pa.table(
        {
            "unit_id": ["u0"],
            "extraction_phrases": [
                [{"phrase_id": "p0", "embedding": [0.1, 0.2]}]
            ],
        }
    )
    opts = _parquet_write_options(table, pa)
    assert opts == {"use_dictionary": ["unit_id"], "write_statistics": ["unit_id"]}


@requires_pyarrow
def test_output_explode_resave_preserves_output_only_columns(tmp_path):
    """from_flow -> save_flows -> from_flow keeps columns stored only in exploded output."""
    from lynguine.access import io

    info = tmp_path / "info"
    info.mkdir()
    _write_yaml(
        info / "units.yml",
        [
            {"unit_id": "u0", "doc_id": "d0"},
            {"unit_id": "u1", "doc_id": "d1"},
        ],
    )
    _write_yaml(
        info / "phrase_cache.yml",
        [
            {
                "unit_id": "u0",
                "note": "initial",
                "extraction_phrases": [
                    {"phrase_id": "p0", "phrase": "first"},
                ],
            },
            {
                "unit_id": "u1",
                "note": "initial",
                "extraction_phrases": [
                    {"phrase_id": "p1", "phrase": "second"},
                ],
            },
        ],
    )
    # Seed phrases.parquet with an output-only 'embedding' column that does NOT
    # exist inside phrase_cache.yml's extraction_phrases dicts (and no drop_incomplete).
    seeded = pd.DataFrame(
        {
            "phrase_id": ["p0", "p1"],
            "unit_id": ["u0", "u1"],
            "doc_id": ["d0", "d1"],
            "phrase": ["first", "second"],
            "embedding": [[0.1, 0.2], [0.3, 0.4]],
        }
    )
    io.write_data(
        seeded,
        {
            "type": "parquet",
            "filename": "phrases.parquet",
            "directory": str(info),
            "base_directory": str(tmp_path),
            "index": "phrase_id",
        },
    )

    stage_spec = {
        "input": {
            "type": "yaml",
            "filename": "units.yml",
            "directory": "info",
            "index": "unit_id",
        },
        "cache": {
            "type": "yaml",
            "filename": "phrase_cache.yml",
            "directory": "info",
            "index": "unit_id",
        },
        "output": {
            "type": "parquet",
            "filename": "phrases.parquet",
            "directory": "info",
            "index": "phrase_id",
            "explode": {
                "field": "extraction_phrases",
                "index": "phrase_id",
                "inherit": ["unit_id", "doc_id"],
            },
        },
    }
    cdf = CustomDataFrame.from_flow(_interface(tmp_path, "_stage.yml", stage_spec))
    assert list(cdf.index) == ["u0", "u1"]
    assert list(cdf._d["output"].columns) == []

    cdf.set_index("u0")
    cdf.set_value_column("edited-note", "note")
    cdf.save_flows()

    read_spec = {
        "input": {
            "type": "parquet",
            "filename": "phrases.parquet",
            "directory": "info",
            "index": "phrase_id",
        }
    }
    after_first_resave = CustomDataFrame.from_flow(
        _interface(tmp_path, "_read.yml", read_spec)
    )
    assert list(after_first_resave.index) == ["p0", "p1"]
    assert "embedding" in after_first_resave.columns
    assert np.allclose(after_first_resave.at["p0", "embedding"], [0.1, 0.2])
    assert np.allclose(after_first_resave.at["p1", "embedding"], [0.3, 0.4])

    # Partial in-memory override on p0 updates p0 while preserving p1 from snapshot.
    cdf._d["output"] = pd.DataFrame(
        {"embedding": [[0.75, 0.25]]},
        index=pd.Index(["p0"], name="phrase_id"),
    )
    cdf.save_flows()
    after_partial_update = CustomDataFrame.from_flow(
        _interface(tmp_path, "_read2.yml", read_spec)
    )
    assert np.allclose(after_partial_update.at["p0", "embedding"], [0.75, 0.25])
    assert np.allclose(after_partial_update.at["p1", "embedding"], [0.3, 0.4])

    # Explode index declared only under output.explode.index and duplicate on-disk keys deduplicate.
    _write_yaml(
        info / "dup_phrases.yml",
        [
            {"phrase_id": "p0", "phrase": "first", "tag": "keep-first"},
            {"phrase_id": "p0", "phrase": "first", "tag": "drop-second"},
        ],
    )
    dup_stage_spec = {
        "input": {"type": "yaml", "filename": "units.yml", "directory": "info", "index": "unit_id"},
        "cache": {"type": "yaml", "filename": "phrase_cache.yml", "directory": "info", "index": "unit_id"},
        "output": {
            "type": "yaml",
            "filename": "dup_phrases.yml",
            "directory": "info",
            "explode": {"field": "extraction_phrases", "index": "phrase_id"},
        },
    }
    dup_cdf = CustomDataFrame.from_flow(_interface(tmp_path, "_dup_stage.yml", dup_stage_spec))
    dup_cdf.save_flows()
    dup_saved = yaml.safe_load((info / "dup_phrases.yml").read_text(encoding="utf-8"))
    by_pid = {row["phrase_id"]: row for row in dup_saved}
    assert by_pid["p0"]["tag"] == "keep-first"




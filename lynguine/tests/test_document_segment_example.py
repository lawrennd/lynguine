"""Keep the CIP-0013 examples/document_segment flows runnable."""

from __future__ import annotations

from pathlib import Path

import pytest

fitz = pytest.importorskip("fitz")

import yaml

from lynguine.access.documents.errors import SparseTextLayerError
from lynguine.assess.data import CustomDataFrame
from lynguine.config.interface import Interface

EXAMPLE_DIR = Path(__file__).resolve().parents[2] / "examples" / "document_segment"


@pytest.fixture
def example_cwd(tmp_path, monkeypatch):
    """Copy committed YAML into tmp_path and generate the synthetic PDFs there."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "document_segment_run_example",
        EXAMPLE_DIR / "run_example.py",
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)

    for name in (
        "metadata.yml",
        "metadata_scan.yml",
        "_lynguine.yml",
        "override.yml",
        "filtered.yml",
        "scan.yml",
    ):
        (tmp_path / name).write_text(
            (EXAMPLE_DIR / name).read_text(encoding="utf-8"),
            encoding="utf-8",
        )
    module.build_fixtures(tmp_path / "data")
    (tmp_path / "out").mkdir()
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _flow(directory: Path, user_file: str):
    interface = Interface.from_file(
        user_file=user_file,
        directory=str(directory),
        allowed_roots=[str(directory)],
    )
    frame = CustomDataFrame.from_flow(interface)
    frame.save_flows()
    return frame


def _written(directory: Path, filename: str) -> list[dict]:
    path = directory / "out" / filename
    assert path.is_file()
    rows = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(rows, list) and rows
    return rows


def test_example_parity_auto_explodes_units(example_cwd):
    frame = _flow(example_cwd, "_lynguine.yml")
    assert "units" in frame.columns
    rows = _written(example_cwd, "chunks.yml")
    assert len(rows) >= 2
    assert all("text" in row and "unit_id" in row for row in rows)
    assert {row["filename"] for row in rows} <= {"report.pdf", "chrome_report.pdf"}
    assert {row["segment_strategy"] for row in rows} == {"pub_dialogue.v1"}
    assert all("units" not in row for row in rows)


def test_example_strategy_override(example_cwd):
    _flow(example_cwd, "override.yml")
    rows = _written(example_cwd, "chunks_override.yml")
    assert {row["segment_strategy"] for row in rows} == {"pub_dialogue.v1"}


def test_example_chrome_filter_drops_rows(example_cwd):
    _flow(example_cwd, "_lynguine.yml")
    _flow(example_cwd, "filtered.yml")
    parity = _written(example_cwd, "chunks.yml")
    filtered = _written(example_cwd, "chunks_filtered.yml")
    assert len(filtered) < len(parity)
    chrome_filtered = [row for row in filtered if row["filename"] == "chrome_report.pdf"]
    assert chrome_filtered
    assert not any("ISO 20252" in str(row["text"]) for row in chrome_filtered)


def test_example_scan_raises(example_cwd):
    with pytest.raises(SparseTextLayerError, match="OCR is out of scope"):
        _flow(example_cwd, "scan.yml")

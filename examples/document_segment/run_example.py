"""Build synthetic PDFs and run the CIP-0013 document_segment example flows.

Run from this directory so ``root: data`` resolves here:

    cd examples/document_segment
    python run_example.py

Requires ``lynguine[documents]`` (PyMuPDF). The PDFs are generated; they
are not committed.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent


def _para(n: int, prefix: str = "Text") -> str:
    return " ".join(f"{prefix}{i}" for i in range(n))


FOOTER = (
    "16-005670-01 Final | Public | This work was carried out in accordance with "
    "the requirements of the international quality standard for Market Research, "
    "ISO 20252:2012, and with the Ipsos MORI Terms and Conditions which can be "
    "found at http://www.ipsos-mori.com/terms. © Royal Society 2017"
)


def make_public_dialogue_report(path: Path) -> Path:
    """Single-column report shaped like Sciencewise / ai@cam dialogue PDFs."""
    import fitz

    doc = fitz.open()
    cover = doc.new_page()
    cover.insert_textbox(
        fitz.Rect(72, 200, 520, 400),
        "Public Dialogue on Emerging Technology\nSynthetic fixture — not a real report",
        fontsize=16,
        align=fitz.TEXT_ALIGN_CENTER,
    )
    summary = doc.new_page()
    summary.insert_textbox(
        fitz.Rect(72, 72, 520, 750),
        "Summary\n\n"
        "Participants discussed benefits and concerns about new technology "
        "in public services. " + _para(50, "summary"),
        fontsize=11,
    )
    findings = doc.new_page()
    findings.insert_textbox(
        fitz.Rect(72, 72, 520, 750),
        "Findings\n\n"
        "Members of the public raised concerns about accountability and "
        "transparency when systems make decisions that affect them. "
        + _para(60, "finding"),
        fontsize=11,
    )
    recs = doc.new_page()
    recs.insert_textbox(
        fitz.Rect(72, 72, 520, 750),
        "Recommendations\n\n"
        "Dialogue participants recommended clear human oversight and "
        "published criteria for when automated tools may be used. "
        + _para(50, "rec"),
        fontsize=11,
    )
    refs = doc.new_page()
    refs.insert_textbox(
        fitz.Rect(72, 72, 520, 750),
        "References\n\n"
        "Hopkins Van Mil (2024). AI and the Missions for Government: "
        "insights from a public dialogue.\n\n"
        "Sciencewise (2022). NHS AI Lab Public Dialogue on Data Stewardship.\n\n"
        "Royal Society (2004). Nanoscience and nanotechnologies: "
        "opportunities and uncertainties.\n",
        fontsize=10,
    )
    doc.save(path)
    doc.close()
    return path


def make_chrome_report(path: Path) -> Path:
    """Report with a TOC page and repeating footers, so chrome filters can fire."""
    import fitz

    doc = fitz.open()
    cover = doc.new_page()
    cover.insert_textbox(
        fitz.Rect(72, 72, 520, 400),
        "Contents\n"
        "1 Executive summary ........................ 1\n"
        "2 Findings ................................. 5\n"
        "3 Recommendations .......................... 12\n"
        "4 Appendix ................................. 20\n",
        fontsize=11,
    )
    for i in range(4):
        page = doc.new_page()
        page.insert_textbox(fitz.Rect(72, 72, 520, 200), FOOTER, fontsize=9)
        page.insert_textbox(
            fitz.Rect(72, 220, 520, 700),
            f"Page {i + 1} of 5 https://example.org/report "
            f"Finding block {i}. {_para(60, prefix=f'Body{i}')}",
            fontsize=11,
        )
    doc.save(path)
    doc.close()
    return path


def make_scan_like(path: Path, *, pages: int = 2) -> Path:
    """Blank pages → text_layer absent (detection only; no OCR)."""
    import fitz

    doc = fitz.open()
    for _ in range(pages):
        doc.new_page()
    doc.save(path)
    doc.close()
    return path


def build_fixtures(data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    make_public_dialogue_report(data_dir / "report.pdf")
    make_chrome_report(data_dir / "chrome_report.pdf")
    make_scan_like(data_dir / "scan.pdf")


def _load(user_file: str):
    from lynguine.config.interface import Interface

    return Interface.from_file(
        user_file=user_file,
        directory=str(HERE),
        allowed_roots=[str(HERE)],
    )


def run_flow(user_file: str):
    from lynguine.assess.data import CustomDataFrame

    frame = CustomDataFrame.from_flow(_load(user_file))
    frame.save_flows()
    return frame


def main() -> int:
    os.chdir(HERE)
    sys.path.insert(0, str(HERE.parents[1]))

    try:
        import fitz  # noqa: F401
    except ImportError:
        print("Install lynguine[documents] (PyMuPDF) to run this example.", file=sys.stderr)
        return 1

    from lynguine.access.documents.errors import SparseTextLayerError

    build_fixtures(HERE / "data")
    (HERE / "out").mkdir(parents=True, exist_ok=True)

    run_flow("_lynguine.yml")
    run_flow("override.yml")
    run_flow("filtered.yml")

    parity = yaml.safe_load((HERE / "out" / "chunks.yml").read_text(encoding="utf-8"))
    override = yaml.safe_load(
        (HERE / "out" / "chunks_override.yml").read_text(encoding="utf-8")
    )
    filtered = yaml.safe_load(
        (HERE / "out" / "chunks_filtered.yml").read_text(encoding="utf-8")
    )

    print(f"parity (strategy auto, chrome off): {len(parity)} unit rows")
    print(f"override (strategy pub_dialogue.v1): {len(override)} unit rows")
    print(f"filtered (filter_chrome true): {len(filtered)} unit rows")

    strategies = sorted({row["segment_strategy"] for row in parity})
    print(f"auto resolved strategies: {', '.join(strategies)}")

    try:
        run_flow("scan.yml")
    except SparseTextLayerError as exc:
        print(f"scan detection (on_sparse_text error): {exc}")
    else:
        print("scan detection did not raise SparseTextLayerError", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

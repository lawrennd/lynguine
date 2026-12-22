"""Values next to bold labels on a single PDF page.

Generated forms (e.g. admissions reference cover pages) lay out bold,
right-aligned labels with their values in a cell to the right, often in
two columns. PyMuPDF's plain text order interleaves those columns, so
:func:`pdf_label_values` pairs labels and values by position instead.
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

from lynguine.access.paths import resolve_under_roots

from .pdf import _import_fitz

_BOLD_FLAG = 16


def _norm(text: str) -> str:
    return " ".join(str(text).split()).rstrip(":").strip().lower()


def _page_lines(page: Any) -> list[dict[str, Any]]:
    lines = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            spans = [s for s in line["spans"] if s["text"].strip()]
            if not spans:
                continue
            x0, y0, x1, y1 = line["bbox"]
            lines.append(
                {
                    "x0": x0,
                    "y0": y0,
                    "x1": x1,
                    "y1": y1,
                    "text": " ".join("".join(s["text"] for s in spans).split()),
                    "bold": all(
                        s["flags"] & _BOLD_FLAG or "bold" in s["font"].lower()
                        for s in spans
                    ),
                }
            )
    return lines


def label_paragraphs(
    lines: list[dict[str, Any]], label: str, *, gap: float = 30.0
) -> list[str] | None:
    """Paragraphs of the value beside ``label``, or ``None`` if no such label.

    The value is the non-bold lines starting within ``gap`` points right of
    the label's right edge, from the label's row down to the next line that
    starts left of the value column (the next label or body text). Lines
    separated by less than half a line height are wrapped text and joined;
    a larger gap starts a new paragraph.
    """
    target = _norm(label)
    hit = next((l for l in lines if l["bold"] and _norm(l["text"]) == target), None)
    if hit is None:
        return None
    left, right = hit["x1"] - 1.0, hit["x1"] + gap
    stop = min(
        (
            l["y0"]
            for l in lines
            if l["y0"] > hit["y0"] + 2.0 and l["x0"] < left and l["x1"] > hit["x0"]
        ),
        default=math.inf,
    )
    values = sorted(
        (
            l
            for l in lines
            if not l["bold"]
            and left <= l["x0"] <= right
            and hit["y0"] - 2.0 <= l["y0"] < stop - 2.0
        ),
        key=lambda l: (l["y0"], l["x0"]),
    )
    paragraphs: list[list[str]] = []
    prev = None
    for line in values:
        height = prev["y1"] - prev["y0"] if prev else 0.0
        if prev is None or line["y0"] - prev["y1"] > 0.5 * height:
            paragraphs.append([])
        paragraphs[-1].append(line["text"])
        prev = line
    return [" ".join(p) for p in paragraphs]


def _page_number(page: Any) -> int | None:
    if page is None or isinstance(page, bool):
        return None
    try:
        number = float(page)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or number < 1:
        return None
    return int(number)


def pdf_label_values(
    path: str,
    *,
    page: Any = None,
    labels: dict[str, str],
    notes: dict[str, str] | None = None,
    expect: str | None = None,
    occurrence: int = 1,
    missing: Any = None,
    gap: float = 30.0,
    root: str | None = None,
) -> dict[str, Any] | None:
    """Compute helper: read labelled values from one page of a PDF.

    ``labels`` maps output column to the label text on the page (matched
    case-insensitively, trailing colon ignored); the column gets the first
    paragraph of the value, e.g. the option chosen from a fixed list.
    ``notes`` maps further columns to labels whose later paragraphs (free
    text written under the chosen option) are wanted, joined by newlines.

    ``page`` is 1-based, typically a page-range column passed as a row
    arg. ``expect`` is a regex (case-insensitive) that must match a line
    on the page, e.g. the form's header. When ``page`` is empty, 0 or out
    of range and ``expect`` is given, the page used is the
    ``occurrence``-th (1-based) page with a line matching ``expect``.
    When there is no such page, when a given ``page`` fails ``expect``, or
    when a label is not found, columns get ``missing``. A PDF that does
    not exist yet gives ``None`` for every column, so a ``refresh: false``
    compute retries later.

    Returns a flat ``{column: value}`` dict, so one compute with a list
    ``field`` fills every column.

    YAML sketch::

        - field: [Ref1Ranking, Ref1RankingNote]
          function: pdf_label_values
          refresh: false
          row_args:
            path: applicationPdf
            page: Ref1FirstPage
          args:
            root: ../files
            expect: "^Academic reference for"
            labels: {Ref1Ranking: Academic ranking}
            notes: {Ref1RankingNote: Academic ranking}
    """
    notes = notes or {}
    columns = list(labels) + [c for c in notes if c not in labels]
    if root is not None:
        p = Path(path)
        if not p.is_absolute():
            path = str(Path(root) / p)
        path = str(
            resolve_under_roots(path, [str(Path(root).expanduser().resolve())])
        )
    if not Path(path).is_file():
        return {column: None for column in columns}

    result = {column: missing for column in columns}
    pattern = re.compile(expect, re.IGNORECASE) if expect is not None else None

    def matches(lines: list[dict[str, Any]]) -> bool:
        return pattern is None or any(pattern.search(l["text"]) for l in lines)

    number = _page_number(page)
    fitz = _import_fitz()
    doc = fitz.open(path)
    try:
        if number is not None and number <= doc.page_count:
            lines = _page_lines(doc[number - 1])
            if not matches(lines):
                return result
        elif pattern is None:
            return result
        else:
            found = 0
            for candidate in doc:
                lines = _page_lines(candidate)
                if matches(lines):
                    found += 1
                    if found == occurrence:
                        break
            else:
                return result
    finally:
        doc.close()

    for column, label in labels.items():
        paragraphs = label_paragraphs(lines, label, gap=gap)
        if paragraphs:
            result[column] = paragraphs[0]
    for column, label in notes.items():
        paragraphs = label_paragraphs(lines, label, gap=gap)
        if paragraphs is not None:
            result[column] = "\n".join(paragraphs[1:]) if len(paragraphs) > 1 else missing
    return result

"""Apply RedactTerms to a PDF (CIP-001A / REQ-0011).

Uses PyMuPDF redaction annotations. Does not discover terms — callers pass
an explicit list (from extract, contact collect, or manual entry).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from lynguine.util.redact import (
    RedactTerm,
    coerce_terms,
    redaction_warnings,
    term_search_pattern,
)

from .pdf import _import_fitz

_EDGE_PUNCT = re.compile(r"^\W+|\W+$", re.UNICODE)


def redact_pdf(
    source: str | Path,
    dest: str | Path,
    terms: Iterable[Any] | None,
    *,
    pages: Sequence[int] | None = None,
    max_pages: int | None = None,
    expected_terms: bool = False,
) -> dict[str, Any]:
    """Redact ``terms`` from ``source`` into ``dest``.

    Parameters
    ----------
    source, dest:
        Filesystem paths.
    terms:
        RedactTerms (or bare strings). Empty terms → copy-like save with
        ``matches=0``. Pass ``expected_terms=True`` when the flow expected
        a non-empty list, so an empty list returns a warning.
    pages:
        0-based page indices to search. If omitted, all pages up to
        ``max_pages`` (when set) or the whole document.
    max_pages:
        When ``pages`` is omitted, only the first N pages (1-based count).
    expected_terms:
        When true, an empty term list is a visible warning, not silent
        success.

    Returns
    -------
    dict with ``matches``, ``warnings``, ``dest``, ``terms``, ``pages``.
    """
    fitz = _import_fitz()
    src = Path(source)
    dst = Path(dest)
    if not src.is_file():
        raise FileNotFoundError(f"PDF not found: {src}")

    coerced = coerce_terms(terms)
    page_indices: list[int] = []
    matches = 0
    doc = fitz.open(src)
    try:
        page_indices = _resolve_pages(doc.page_count, pages=pages, max_pages=max_pages)
        for i in page_indices:
            page = doc[i]
            page_text = page.get_text("text") or ""
            for term in coerced:
                if not term_search_pattern(term).search(page_text):
                    continue
                for rect in _search_rects(page, term):
                    page.add_redact_annot(rect, fill=(0, 0, 0))
                    matches += 1
            page.apply_redactions()
        dst.parent.mkdir(parents=True, exist_ok=True)
        doc.save(dst, garbage=4, deflate=True)
    finally:
        doc.close()

    return {
        "matches": matches,
        "warnings": redaction_warnings(
            coerced, matches=matches, expected_terms=expected_terms
        ),
        "dest": str(dst),
        "terms": len(coerced),
        "pages": list(page_indices),
    }


def _resolve_pages(
    page_count: int,
    *,
    pages: Sequence[int] | None,
    max_pages: int | None,
) -> list[int]:
    if pages is not None:
        return [int(p) for p in pages if 0 <= int(p) < page_count]
    limit = page_count if max_pages is None else min(page_count, max(0, int(max_pages)))
    return list(range(limit))


def _term_match(term: RedactTerm) -> str:
    match = str(term.get("match") or "").strip().lower()
    if match in {"whole_word", "literal"}:
        return match
    kind = str(term.get("kind") or "other")
    return "whole_word" if kind == "name" else "literal"


def _token_core(token: str) -> str:
    """Strip edge punctuation so ``At.`` still matches whole-word ``At``."""
    return _EDGE_PUNCT.sub("", token or "")


def _search_rects(page: Any, term: RedactTerm) -> list[Any]:
    """Boxes for ``term``; whole-word names use word tokens, not substrings."""
    if _term_match(term) == "whole_word":
        return _whole_word_rects(page, term)
    return _literal_rects(page, term)


def _literal_rects(page: Any, term: RedactTerm) -> list[Any]:
    """PyMuPDF substring boxes; used for emails, URLs, and other literal terms."""
    value = term["value"]
    try:
        hits = page.search_for(value)
    except Exception:
        hits = []
    if hits:
        return list(hits)
    # Multi-word names may be stored with different whitespace in the PDF.
    collapsed = " ".join(value.split())
    if collapsed != value:
        try:
            hits = page.search_for(collapsed)
        except Exception:
            hits = []
        if hits:
            return list(hits)
    return []


def _whole_word_rects(page: Any, term: RedactTerm) -> list[Any]:
    """Union of word boxes whose cores match the term parts, case-insensitive.

    ``page.search_for`` is a substring search, so ``At`` would otherwise
    box letters inside ``Mathematics``. Word tokens keep the shared
    whole-word matcher honest on the PDF path.
    """
    parts = [_token_core(p) for p in term["value"].split() if _token_core(p)]
    if not parts:
        return []
    try:
        words = list(page.get_text("words") or [])
    except Exception:
        return []
    n = len(parts)
    wanted = [p.casefold() for p in parts]
    rects: list[Any] = []
    for i in range(0, max(0, len(words) - n + 1)):
        window = words[i : i + n]
        cores = [_token_core(str(w[4])).casefold() for w in window]
        if cores != wanted:
            continue
        rects.extend(_rects_for_word_span(page, window))
    return rects


def _rects_for_word_span(page: Any, words: Sequence[Any]) -> list[Any]:
    """One box per line so a wrapped name does not cover unrelated text."""
    if not words:
        return []
    groups: list[list[Any]] = [[words[0]]]
    for word in words[1:]:
        prev = groups[-1][-1]
        same_line = word[5] == prev[5] and word[6] == prev[6]
        if same_line:
            groups[-1].append(word)
        else:
            groups.append([word])
    rects: list[Any] = []
    for group in groups:
        rect = type(page.rect)(group[0][0], group[0][1], group[0][2], group[0][3])
        for word in group[1:]:
            rect |= type(page.rect)(word[0], word[1], word[2], word[3])
        rects.append(rect)
    return rects

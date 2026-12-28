"""Shared RedactTerms contract and text apply (CIP-001A / REQ-0011).

Identification (collect) lives with producers; this module owns the term
shape, matching, and ``redact_text``. PDF apply is ``redact_pdf``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any, Literal, TypedDict

MatchPolicy = Literal["whole_word", "literal"]
TermKind = Literal[
    "name",
    "email",
    "phone",
    "url",
    "linkedin",
    "scholar",
    "orcid",
    "researchgate",
    "github",
    "twitter",
    "website",
    "other",
]


class RedactTerm(TypedDict, total=False):
    """One string to remove or obscure.

    ``value`` is required. ``kind`` selects the text placeholder (and later
    PDF styling). ``match`` defaults to ``whole_word`` for names and
    ``literal`` for everything else.
    """

    value: str
    kind: TermKind | str
    match: MatchPolicy | str
    source: str


_PLACEHOLDER = {
    "name": "[name]",
    "email": "[email]",
    "phone": "[phone]",
    "url": "[url]",
    "linkedin": "[linkedin]",
    "scholar": "[scholar]",
    "orcid": "[orcid]",
    "researchgate": "[researchgate]",
    "github": "[github]",
    "twitter": "[twitter]",
    "website": "[website]",
    "other": "[redacted]",
}

_MAILTO_MD_RE = re.compile(
    r"\[([^\]]*)\]\(mailto:[^)]+\)", re.IGNORECASE
)


def _default_match(kind: str) -> MatchPolicy:
    return "whole_word" if kind == "name" else "literal"


def coerce_terms(terms: Iterable[Any] | None) -> list[RedactTerm]:
    """Normalise caller input into RedactTerm dicts (deduped, longest first).

    Deduplicate by case-folded ``value``. When the same value appears more
    than once, keep the first non-``other`` kind and prefer ``whole_word``
    when either side requests it (name safety).
    """
    by_value: dict[str, RedactTerm] = {}
    order: list[str] = []
    term: RedactTerm
    for raw in terms or []:
        if raw is None:
            continue
        if isinstance(raw, str):
            value = raw.strip()
            if not value:
                continue
            kind: str = "other"
            match: str = "literal"
            source = ""
            term = {"value": value, "kind": kind, "match": match}
        elif isinstance(raw, dict):
            value = str(raw.get("value") or "").strip()
            if not value:
                continue
            kind = str(raw.get("kind") or "other").strip().lower() or "other"
            match = str(raw.get("match") or _default_match(kind)).strip().lower()
            if match not in {"whole_word", "literal"}:
                match = _default_match(kind)
            source = str(raw.get("source") or "").strip()
            term = {"value": value, "kind": kind, "match": match}
            if source:
                term["source"] = source
        else:
            continue
        key = term["value"].casefold()
        if key not in by_value:
            by_value[key] = term
            order.append(key)
            continue
        existing = by_value[key]
        if existing.get("kind") in (None, "", "other") and term.get("kind") not in (
            None,
            "",
            "other",
        ):
            existing["kind"] = term["kind"]
        if term.get("match") == "whole_word" or existing.get("kind") == "name":
            existing["match"] = "whole_word"
        if term.get("source") and not existing.get("source"):
            existing["source"] = term["source"]
    out = [by_value[k] for k in order]
    out.sort(key=lambda t: len(t["value"]), reverse=True)
    return out


def term_search_pattern(term: RedactTerm) -> re.Pattern[str]:
    """Compile a search pattern for one term (shared by text and PDF)."""
    value = term["value"]
    match = str(term.get("match") or _default_match(str(term.get("kind") or "other")))
    if match == "whole_word":
        parts = [re.escape(p) for p in value.split() if p]
        if not parts:
            return re.compile(r"(?!x)x")  # never matches
        body = r"\s+".join(parts)
        return re.compile(rf"\b{body}\b", re.IGNORECASE)
    return re.compile(re.escape(value), re.IGNORECASE)


def placeholder_for(term: RedactTerm) -> str:
    kind = str(term.get("kind") or "other").lower()
    return _PLACEHOLDER.get(kind, _PLACEHOLDER["other"])


def count_term_matches(text: Any, terms: Iterable[Any] | None = None) -> int:
    """Count RedactTerm hits in *text* with the shared matcher."""
    raw = "" if text is None else str(text)
    if not raw:
        return 0
    matches = 0
    for term in coerce_terms(terms):
        matches += len(term_search_pattern(term).findall(raw))
    return matches


def redaction_warnings(
    terms: Iterable[Any] | None,
    *,
    matches: int,
    expected_terms: bool = False,
) -> list[str]:
    """Visible apply-step warnings for empty expected terms or zero hits.

    Empty terms with ``expected_terms=False`` stay a successful no-op.
    Empty terms with ``expected_terms=True``, or non-empty terms with
    ``matches=0``, return a warning so the caller cannot treat the apply
    as silent success.
    """
    coerced = coerce_terms(terms)
    warnings: list[str] = []
    if expected_terms and not coerced:
        warnings.append(
            "Expected redaction terms were empty; "
            "output may still expose identity strings."
        )
    if coerced and matches == 0:
        warnings.append(
            "No matches for configured redaction terms; "
            "output may still expose identity strings."
        )
    return warnings


def redact_text(text: Any, terms: Iterable[Any] | None = None) -> str:
    """Apply RedactTerms to plain text (no PDF).

    Also collapses leftover ``[label](mailto:…)`` links to the label after
    email placeholders are applied.
    """
    if text is None:
        return ""
    out = str(text)
    if not out:
        return ""
    for term in coerce_terms(terms):
        out = term_search_pattern(term).sub(placeholder_for(term), out)
    out = _MAILTO_MD_RE.sub(r"\1", out)
    return out


def apply_redact_text(
    text: Any,
    terms: Iterable[Any] | None = None,
    *,
    expected_terms: bool = False,
) -> dict[str, Any]:
    """Apply RedactTerms to text and return a visible outcome payload.

    ``redact_text`` stays the string helper. This wrapper adds ``matches``
    and ``warnings`` so an empty expected term list, or zero hits, is not
    silent success.
    """
    original = "" if text is None else str(text)
    redacted = redact_text(original, terms)
    matches = count_term_matches(original, terms)
    return {
        "text": redacted,
        "matches": matches,
        "warnings": redaction_warnings(
            terms, matches=matches, expected_terms=expected_terms
        ),
        "terms": len(coerce_terms(terms)),
    }

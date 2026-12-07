"""Dialogue-oriented access helpers over CIP-0013 ``document_segment`` (CIP-0020 A).

These names used to live only in referia's assess compute surface. Under sole
restricted mode they belong on lynguine access so YAML can call them without a
vongole admission or referia dual registry.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from .segment import document_segment

__all__ = [
    "dialogue_doc_id",
    "stamp_dialogue_doc_ids",
    "segment_dialogue_units",
]


def _blank(value: Any) -> bool:
    if value is None:
        return True
    try:
        if value != value:  # NaN
            return True
    except Exception:
        pass
    return str(value).strip() in ("", "nan", "None")


def _word_count(text: Any) -> int:
    return len(str(text or "").split())


def dialogue_doc_id(
    *,
    doc_id: Any = None,
    participant_id: Any = None,
    round: Any = None,
    filename: Any = None,
    format: Any = None,
    **_: Any,
) -> Any:
    """Paper document grain: ``{round}::{participant_id}`` for chatbot, filename for workshops.

    Recollective dumps are two files covering many conversations. Packing
    ``filename`` would weight 2 chatbot documents against many workshops.
    ``format`` is accepted for call compatibility; packing keys off
    ``participant_id`` when present.
    """
    del format  # call-compat only
    if not _blank(participant_id):
        pid = str(participant_id).strip()
        rnd = str(round).strip() if not _blank(round) else ""
        return f"{rnd}::{pid}" if rnd else pid
    if not _blank(doc_id):
        return doc_id
    return None if _blank(filename) else filename


def stamp_dialogue_doc_ids(
    units: Sequence[Mapping[str, Any]] | None,
    *,
    round: Any = None,
    filename: Any = None,
    format: Any = None,
    min_unit_words: int | None = None,
    **_: Any,
) -> list[dict[str, Any]]:
    """Stamp ``doc_id`` on each unit dict. Optionally drop units under ``min_unit_words``."""
    out: list[dict[str, Any]] = []
    min_words = int(min_unit_words) if min_unit_words not in (None, "") else None
    for item in units or []:
        if hasattr(item, "to_dict"):
            item = item.to_dict()
        if not isinstance(item, Mapping):
            continue
        row = dict(item)
        if min_words is not None:
            n = row.get("word_count")
            if n is None:
                n = _word_count(row.get("text") or row.get("extract_text") or "")
            if int(n) < min_words:
                continue
        row["doc_id"] = dialogue_doc_id(
            doc_id=row.get("doc_id"),
            participant_id=row.get("participant_id"),
            round=round if not _blank(round) else row.get("round"),
            filename=filename
            if not _blank(filename)
            else row.get("filename") or row.get("source_path"),
            format=format if not _blank(format) else row.get("format"),
        )
        out.append(row)
    return out


def segment_dialogue_units(path: str, **kwargs: Any) -> list[dict[str, Any]]:
    """``document_segment`` then stamp conversation ``doc_id`` (chatbot vs workshop grain)."""
    units = document_segment(path, **kwargs)
    return stamp_dialogue_doc_ids(
        units,
        round=kwargs.get("round"),
        filename=kwargs.get("filename"),
        format=kwargs.get("format"),
        min_unit_words=kwargs.get("min_unit_words"),
    )

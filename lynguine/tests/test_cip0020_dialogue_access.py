"""CIP-0020 A: dialogue access helpers on lynguine compute registry."""

from __future__ import annotations

import math

from lynguine.access.documents import dialogue as dialogue_mod
from lynguine.access.documents.dialogue import (
    _blank,
    dialogue_doc_id,
    segment_dialogue_units,
    stamp_dialogue_doc_ids,
)
from lynguine.assess.compute import Compute
from lynguine.util.text import (
    audit_extract_anonymisation,
    audit_unit_anonymisation,
    redact_contact_pii,
)


def test_dialogue_doc_id_chatbot_and_workshop():
    assert (
        dialogue_doc_id(participant_id="p1", round="R1", filename="dump.docx")
        == "R1::p1"
    )
    assert (
        dialogue_doc_id(participant_id="p1", round=None, filename="dump.docx")
        == "p1"
    )
    assert (
        dialogue_doc_id(participant_id=None, filename="workshop.docx")
        == "workshop.docx"
    )
    assert dialogue_doc_id(doc_id="kept-id", filename="ignored.docx") == "kept-id"
    assert dialogue_doc_id(participant_id=None, doc_id=None, filename=None) is None
    # format is call-compat only
    assert (
        dialogue_doc_id(
            participant_id="p2",
            round="R2",
            filename="x.docx",
            format="chatbot",
        )
        == "R2::p2"
    )


def test_blank_handles_nan_and_weird_equality():
    assert _blank(None) is True
    assert _blank(float("nan")) is True
    assert _blank(math.nan) is True
    assert _blank("") is True
    assert _blank("nan") is True
    assert _blank("None") is True
    assert _blank("ok") is False

    class Boom:
        def __ne__(self, other):  # noqa: ANN001
            raise RuntimeError("nope")

        def __str__(self) -> str:
            return "ok"

    assert _blank(Boom()) is False


def test_stamp_dialogue_doc_ids_filters_short_units():
    units = [
        {"text": "one two", "participant_id": "a", "round": "R"},
        {"text": "one two three four five", "participant_id": "b", "round": "R"},
        {"text": "ignored", "word_count": 10, "participant_id": "c", "round": "R"},
    ]
    out = stamp_dialogue_doc_ids(units, min_unit_words=4)
    assert [u["doc_id"] for u in out] == ["R::b", "R::c"]


def test_stamp_dialogue_doc_ids_to_dict_and_skips_non_mapping():
    class Row:
        def to_dict(self):
            return {
                "text": "enough words here for sure",
                "participant_id": "z",
                "round": "R0",
            }

    out = stamp_dialogue_doc_ids(
        [Row(), "skip-me", 3, None, {"text": "also enough words yes", "filename": "w.docx"}],
        min_unit_words=3,
    )
    assert len(out) == 2
    assert out[0]["doc_id"] == "R0::z"
    assert out[1]["doc_id"] == "w.docx"


def test_stamp_dialogue_doc_ids_uses_row_round_and_source_path():
    out = stamp_dialogue_doc_ids(
        [
            {
                "extract_text": "five tokens in this unit",
                "participant_id": "p",
                "round": "from-row",
                "source_path": "files/a.docx",
            }
        ],
        round=None,
        filename=None,
        min_unit_words=3,
    )
    assert out[0]["doc_id"] == "from-row::p"


def test_stamp_dialogue_doc_ids_empty_and_none_units():
    assert stamp_dialogue_doc_ids(None) == []
    assert stamp_dialogue_doc_ids([]) == []


def test_segment_dialogue_units_composes_segment_and_stamp(monkeypatch):
    seen = {}

    def fake_segment(path, **kwargs):
        seen["path"] = path
        seen["kwargs"] = kwargs
        return [
            {
                "text": "one two three four",
                "participant_id": "px",
            }
        ]

    monkeypatch.setattr(dialogue_mod, "document_segment", fake_segment)
    out = segment_dialogue_units(
        "files/chat.docx",
        strategy="docx_chatbot.v1",
        round="R9",
        filename="chat.docx",
        format="chatbot",
        min_unit_words=2,
    )
    assert seen["path"] == "files/chat.docx"
    assert seen["kwargs"]["strategy"] == "docx_chatbot.v1"
    assert len(out) == 1
    assert out[0]["doc_id"] == "R9::px"


def test_audit_unit_anonymisation_matches_dict_flags():
    raw = "Best regards,\n*Jordan Quill*\nExample Institute"
    extract = redact_contact_pii(
        raw, names=["Jordan Quill", "Jordan", "Quill"]
    )
    d = audit_extract_anonymisation(
        text=raw,
        extract_text=extract,
        sender="Jordan Quill <applicant.example@gmail.com>",
    )
    t = audit_unit_anonymisation(
        text=raw,
        extract_text=extract,
        sender="Jordan Quill <applicant.example@gmail.com>",
    )
    assert t == (
        d["name_leak"],
        d["email_leak"],
        d["phone_leak"],
        d["url_leak"],
        d["expected_name_source"],
        d["anonymise_ok"],
    )
    assert t[-1] is True


def test_audit_unit_anonymisation_leak_tuple():
    raw = "Hi, I'm Jordan Quill."
    t = audit_unit_anonymisation(
        text=raw,
        extract_text=raw,
        sender="Jordan Quill <applicant.example@gmail.com>",
    )
    assert t[0] is True  # name_leak
    assert t[-1] is False  # anonymise_ok


def test_access_registry_lists_cip0020_a_names():
    compute = Compute({})
    entries = {f["name"]: f for f in compute._compute_functions_list()}
    for name in (
        "document_segment",
        "stamp_dialogue_doc_ids",
        "segment_dialogue_units",
        "audit_extract_anonymisation",
        "audit_unit_anonymisation",
    ):
        assert name in entries
        assert callable(entries[name]["function"])
    # Defaults on the composite match dialogue YAML expectations
    assert entries["segment_dialogue_units"]["default_args"]["aspect"] == "dialogue_units"
    assert entries["segment_dialogue_units"]["function"] is segment_dialogue_units
    assert entries["stamp_dialogue_doc_ids"]["function"] is stamp_dialogue_doc_ids
    assert entries["audit_unit_anonymisation"]["function"] is audit_unit_anonymisation

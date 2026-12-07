"""CIP-0020 A: dialogue access helpers on lynguine compute registry."""

from __future__ import annotations

from lynguine.access.documents.dialogue import (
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


def test_stamp_dialogue_doc_ids_filters_short_units():
    units = [
        {"text": "one two", "participant_id": "a", "round": "R"},
        {"text": "one two three four five", "participant_id": "b", "round": "R"},
    ]
    out = stamp_dialogue_doc_ids(units, min_unit_words=4)
    assert len(out) == 1
    assert out[0]["doc_id"] == "R::b"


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


def test_access_registry_lists_cip0020_a_names():
    compute = Compute({})
    names = {f["name"] for f in compute._compute_functions_list()}
    assert "document_segment" in names
    assert "stamp_dialogue_doc_ids" in names
    assert "segment_dialogue_units" in names
    assert "audit_extract_anonymisation" in names
    assert "audit_unit_anonymisation" in names
    # Callable without referring to referia
    assert callable(segment_dialogue_units)

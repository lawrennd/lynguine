"""RedactTerms contract and text apply (CIP-001A / REQ-0011)."""

from lynguine.util.redact import (
    apply_redact_text,
    coerce_terms,
    count_term_matches,
    placeholder_for,
    redact_text,
)
from lynguine.util.text import collect_contact_pii_terms, redact_contact_pii


def test_coerce_terms_dedupes_and_longest_first():
    terms = coerce_terms(
        [
            {"value": "Ali", "kind": "name", "match": "whole_word"},
            {"value": "Ali Ghasemzadeh", "kind": "name"},
            "Ali",
            {"value": "", "kind": "email"},
        ]
    )
    assert [t["value"] for t in terms] == ["Ali Ghasemzadeh", "Ali"]
    assert terms[0]["match"] == "whole_word"


def test_redact_text_whole_word_does_not_eat_mathematics():
    text = "Mathematics candidates that help Computational work"
    out = redact_text(
        text,
        [
            {"value": "At", "kind": "name", "match": "whole_word"},
            {"value": "an", "kind": "name", "match": "whole_word"},
        ],
    )
    assert out == text
    assert "M[name]" not in out


def test_placeholder_for_kinds():
    assert placeholder_for({"value": "x", "kind": "email"}) == "[email]"
    assert placeholder_for({"value": "x", "kind": "linkedin"}) == "[linkedin]"
    assert placeholder_for({"value": "x", "kind": "other"}) == "[redacted]"


def test_collect_then_apply_matches_wrapper():
    text = (
        "Contact Ali Ghasemzadeh at ali.g@example.com "
        "or +91 99717 90675."
    )
    terms = collect_contact_pii_terms(text, names=["Ali Ghasemzadeh"])
    kinds = {t["kind"] for t in terms}
    assert "email" in kinds and "phone" in kinds and "name" in kinds
    via_terms = redact_text(text, terms)
    via_wrap = redact_contact_pii(text, names=["Ali Ghasemzadeh"])
    assert "[email]" in via_terms and "[phone]" in via_terms and "[name]" in via_terms
    assert "ali.g@example.com" not in via_terms
    assert via_terms == via_wrap


def test_count_term_matches_blank_text_is_zero():
    terms = [{"value": "Ada", "kind": "name", "match": "whole_word"}]
    assert count_term_matches(None, terms) == 0
    assert count_term_matches("", terms) == 0
    blank = apply_redact_text(None, terms)
    assert blank["text"] == ""
    assert blank["matches"] == 0


def test_apply_redact_text_empty_without_expected_is_quiet():
    result = apply_redact_text("Keep this visible.", [])
    assert result["text"] == "Keep this visible."
    assert result["matches"] == 0
    assert result["warnings"] == []


def test_apply_redact_text_expected_empty_warns():
    result = apply_redact_text("Keep this visible.", [], expected_terms=True)
    assert result["matches"] == 0
    assert result["warnings"]
    assert "Expected redaction terms were empty" in result["warnings"][0]


def test_apply_redact_text_zero_match_warns():
    result = apply_redact_text(
        "No identity strings here.",
        [{"value": "Missing Author", "kind": "name", "match": "whole_word"}],
    )
    assert result["matches"] == 0
    assert result["text"] == "No identity strings here."
    assert result["warnings"]
    assert "No matches" in result["warnings"][0]


def test_apply_redact_text_reports_matches():
    result = apply_redact_text(
        "Mathematics candidates help At work.",
        [{"value": "At", "kind": "name", "match": "whole_word"}],
    )
    assert result["matches"] == 1
    assert result["warnings"] == []
    assert "Mathematics" in result["text"]
    assert "[name]" in result["text"]

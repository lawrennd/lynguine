"""PDF term redaction (CIP-001A / REQ-0011)."""

from __future__ import annotations

import pytest

fitz = pytest.importorskip("fitz")  # PyMuPDF

from lynguine.access.documents import redact_pdf
from lynguine.access.documents.pdf import read_pdf


def _write_text_pdf(path, text: str) -> None:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_textbox(fitz.Rect(72, 72, 500, 750), text, fontsize=11)
    doc.save(path)
    doc.close()


def test_redact_pdf_removes_planted_author_string(tmp_path):
    src = tmp_path / "paper.pdf"
    dst = tmp_path / "paper_redacted.pdf"
    body = (
        "Alice Example and Bob Example study machine learning. "
        + " ".join(f"word{i}" for i in range(40))
    )
    _write_text_pdf(src, body)

    result = redact_pdf(
        src,
        dst,
        [
            {"value": "Alice Example", "kind": "name", "match": "whole_word"},
            {"value": "Bob Example", "kind": "name", "match": "whole_word"},
        ],
    )
    assert result["matches"] >= 1
    assert result["warnings"] == []
    assert dst.is_file()

    redacted = read_pdf(str(dst), allowed_roots=[str(tmp_path)])
    assert "Alice Example" not in redacted.full_text
    assert "Bob Example" not in redacted.full_text
    assert "machine learning" in redacted.full_text


def test_redact_pdf_zero_match_warning(tmp_path):
    src = tmp_path / "plain.pdf"
    dst = tmp_path / "plain_out.pdf"
    _write_text_pdf(src, "No identity strings here. " + " ".join(f"w{i}" for i in range(40)))

    result = redact_pdf(
        src,
        dst,
        [{"value": "Missing Author", "kind": "name", "match": "whole_word"}],
    )
    assert result["matches"] == 0
    assert result["warnings"]
    assert "No matches" in result["warnings"][0]
    assert dst.is_file()


def test_redact_pdf_empty_terms_no_warning(tmp_path):
    src = tmp_path / "copy.pdf"
    dst = tmp_path / "copy_out.pdf"
    _write_text_pdf(src, "Keep this text visible.")
    result = redact_pdf(src, dst, [])
    assert result["matches"] == 0
    assert result["warnings"] == []
    assert "Keep this text visible" in read_pdf(
        str(dst), allowed_roots=[str(tmp_path)]
    ).full_text


def test_redact_pdf_expected_empty_terms_warns(tmp_path):
    src = tmp_path / "expected.pdf"
    dst = tmp_path / "expected_out.pdf"
    _write_text_pdf(src, "Keep this text visible.")
    result = redact_pdf(src, dst, [], expected_terms=True)
    assert result["matches"] == 0
    assert result["warnings"]
    assert "Expected redaction terms were empty" in result["warnings"][0]
    assert "Keep this text visible" in read_pdf(
        str(dst), allowed_roots=[str(tmp_path)]
    ).full_text


def test_redact_pdf_whole_word_does_not_eat_mathematics(tmp_path):
    src = tmp_path / "math.pdf"
    dst = tmp_path / "math_out.pdf"
    body = (
        "I am at an early stage. Mathematics candidates study Computational work."
    )
    _write_text_pdf(src, body)

    result = redact_pdf(
        src,
        dst,
        [{"value": "At", "kind": "name", "match": "whole_word"}],
    )
    assert result["matches"] == 1
    text = read_pdf(str(dst), allowed_roots=[str(tmp_path)]).full_text
    assert "Mathematics" in text
    assert "candidates" in text
    assert "Computational" in text
    assert "I am at an early stage" not in text
    assert "I am" in text and "an early stage" in text


def test_redact_pdf_whole_word_does_not_eat_alice_for_ali(tmp_path):
    src = tmp_path / "ali.pdf"
    dst = tmp_path / "ali_out.pdf"
    _write_text_pdf(src, "Ali met Alice Example in the lab.")
    result = redact_pdf(
        src,
        dst,
        [{"value": "Ali", "kind": "name", "match": "whole_word"}],
    )
    assert result["matches"] == 1
    text = read_pdf(str(dst), allowed_roots=[str(tmp_path)]).full_text
    assert "Alice Example" in text
    assert "Ali met" not in text
    assert "met Alice" in text


def test_redact_pdf_whole_word_matches_trailing_punctuation(tmp_path):
    src = tmp_path / "punct.pdf"
    dst = tmp_path / "punct_out.pdf"
    _write_text_pdf(src, "Thanks, At. Contact Alice Example, please.")
    result = redact_pdf(
        src,
        dst,
        [
            {"value": "At", "kind": "name", "match": "whole_word"},
            {"value": "Alice Example", "kind": "name", "match": "whole_word"},
        ],
    )
    assert result["matches"] >= 2
    text = read_pdf(str(dst), allowed_roots=[str(tmp_path)]).full_text
    assert "Thanks" in text
    assert "please" in text
    assert "At." not in text
    assert "Alice Example" not in text


def test_redact_pdf_literal_email_still_matches(tmp_path):
    src = tmp_path / "mail.pdf"
    dst = tmp_path / "mail_out.pdf"
    _write_text_pdf(src, "Write to ali.g@example.com today.")
    result = redact_pdf(
        src,
        dst,
        [{"value": "ali.g@example.com", "kind": "email", "match": "literal"}],
    )
    assert result["matches"] >= 1
    text = read_pdf(str(dst), allowed_roots=[str(tmp_path)]).full_text
    assert "ali.g@example.com" not in text
    assert "today" in text

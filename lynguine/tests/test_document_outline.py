"""Tests for section page ranges from PDF bookmarks."""

from __future__ import annotations

import pytest

from lynguine.access.documents import outline_ranges, pdf_outline_ranges
from lynguine.access.paths import PathEscapeError
from lynguine.assess.compute import Compute

PANEL_SECTIONS = [
    {"name": "ref1", "match": "^academic ref"},
    {"name": "ref2", "match": "^academic ref"},
    {"name": "transcripts", "match": "^academic", "merge": True},
    {"name": "cv", "match": "^(cv|curriculum vitae)$"},
    {"name": "gatesRef", "match": "^personal ref"},
]

PANEL_TOC = [
    [1, "Key Info", 1],
    [1, "Curriculum Vitae", 2],
    [1, "Your Funding", 7],
    [1, "Application form", 1],
    [1, "Academic   Pre decision", 9],
    [1, "Academic ref   Pre decision", 12],
    [1, "Academic ref   Pre decision", 15],
    [1, "CV", 18],
    [1, "Personal ref   Pre decision", 19],
]


def _panel(toc=PANEL_TOC, page_count=21):
    return outline_ranges(
        toc,
        page_count,
        PANEL_SECTIONS,
        after="^application form$",
        leading="form",
    )


def test_panel_pack_ranges():
    r = _panel()
    assert r["form"] == {"first": 1, "last": 8}
    assert r["transcripts"] == {"first": 9, "last": 11}
    assert r["ref1"] == {"first": 12, "last": 14}
    assert r["ref2"] == {"first": 15, "last": 17}
    assert r["cv"] == {"first": 18, "last": 18}
    assert r["gatesRef"] == {"first": 19, "last": 21}
    assert r["unmatched"] == []


def test_form_subsection_bookmarks_before_after_are_ignored():
    # "Curriculum Vitae" form subsection precedes "Application form".
    assert _panel()["cv"]["first"] == 18


def test_contiguous_transcripts_merge():
    toc = PANEL_TOC[:5] + [[1, "Academic   Pre decision", 10]] + PANEL_TOC[5:]
    assert _panel(toc)["transcripts"] == {"first": 9, "last": 11}


def test_missing_section_is_none_and_extras_unmatched():
    toc = PANEL_TOC[:5] + [
        [1, "Academic ref   Pre decision", 12],
        [1, "Academic ref   Pre decision", 14],
        [1, "Academic ref   Pre decision", 16],
        [1, "Mystery", 18],
    ]
    r = _panel(toc, page_count=19)
    assert r["ref2"] == {"first": 14, "last": 15}
    assert r["cv"] == {"first": None, "last": None}
    assert r["gatesRef"] == {"first": None, "last": None}
    assert [u["title"] for u in r["unmatched"]] == [
        "Academic ref   Pre decision",
        "Mystery",
    ]
    assert r["unmatched"][0] == {
        "title": "Academic ref   Pre decision",
        "first": 16,
        "last": 17,
    }


def test_no_after_bookmark_gives_empty_sections():
    r = outline_ranges([[1, "CV", 1]], 3, PANEL_SECTIONS, after="^nope$", leading="form")
    assert r["form"] == {"first": 1, "last": 3}
    assert r["cv"] == {"first": None, "last": None}


def test_reserved_and_invalid_section_specs():
    with pytest.raises(ValueError):
        outline_ranges([], 1, [{"name": "unmatched", "match": "x"}])
    with pytest.raises(ValueError):
        outline_ranges([], 1, [{"name": "cv"}])


@pytest.fixture
def panel_pdf(tmp_path):
    fitz = pytest.importorskip("fitz")
    doc = fitz.open()
    for _ in range(21):
        doc.new_page()
    doc.set_toc(PANEL_TOC)
    files = tmp_path / "files"
    files.mkdir()
    doc.save(files / "123.pdf")
    doc.close()
    return files


def test_pdf_outline_ranges_reads_bookmarks(panel_pdf):
    kwargs = dict(
        root=str(panel_pdf),
        sections=PANEL_SECTIONS,
        after="^application form$",
        leading="form",
    )
    assert pdf_outline_ranges("123.pdf", **kwargs)["ref2"] == {"first": 15, "last": 17}
    assert pdf_outline_ranges("123.pdf", section="cv", **kwargs) == 18
    assert pdf_outline_ranges("123.pdf", section="gatesRef", bound="last", **kwargs) == 21


def test_pdf_outline_ranges_missing_value(panel_pdf):
    sections = PANEL_SECTIONS + [{"name": "other", "match": "^other$"}]
    kwargs = dict(root=str(panel_pdf), sections=sections, section="other")
    assert pdf_outline_ranges("123.pdf", **kwargs) is None
    assert pdf_outline_ranges("123.pdf", missing=0, **kwargs) == 0


def test_pdf_outline_ranges_absent_file_is_none(panel_pdf):
    kwargs = dict(root=str(panel_pdf), sections=PANEL_SECTIONS, missing=0)
    assert pdf_outline_ranges("456.pdf", section="cv", **kwargs) is None
    assert pdf_outline_ranges("456.pdf", **kwargs) is None


def test_pdf_outline_ranges_errors(panel_pdf):
    kwargs = dict(root=str(panel_pdf), sections=PANEL_SECTIONS)
    with pytest.raises(ValueError):
        pdf_outline_ranges("123.pdf", section="nope", **kwargs)
    with pytest.raises(ValueError):
        pdf_outline_ranges("123.pdf", section="cv", bound="middle", **kwargs)


def test_pdf_outline_ranges_fields_mapping(panel_pdf):
    kwargs = dict(
        root=str(panel_pdf),
        sections=PANEL_SECTIONS,
        after="^application form$",
        leading="form",
    )
    fields = {"Ref2FirstPage": "ref2.first", "Ref2LastPage": "ref2.last", "CVFirstPage": "cv.first"}
    assert pdf_outline_ranges("123.pdf", fields=fields, **kwargs) == {
        "Ref2FirstPage": 15,
        "Ref2LastPage": 17,
        "CVFirstPage": 18,
    }
    assert pdf_outline_ranges("456.pdf", fields=fields, **kwargs) == {
        "Ref2FirstPage": None,
        "Ref2LastPage": None,
        "CVFirstPage": None,
    }
    with pytest.raises(ValueError):
        pdf_outline_ranges("123.pdf", fields={"X": "cv.middle"}, **kwargs)
    with pytest.raises(ValueError):
        pdf_outline_ranges("123.pdf", fields={"X": "nope.first"}, **kwargs)


def test_pdf_outline_ranges_fields_present(panel_pdf):
    sections = PANEL_SECTIONS + [{"name": "other", "match": "^other$"}]
    kwargs = dict(
        root=str(panel_pdf),
        sections=sections,
        after="^application form$",
        leading="form",
        missing=0,
    )
    fields = {
        "CVPresent": "cv.present",
        "OtherPresent": "other.present",
        "OtherFirstPage": "other.first",
    }
    assert pdf_outline_ranges("123.pdf", fields=fields, **kwargs) == {
        "CVPresent": True,
        "OtherPresent": False,
        "OtherFirstPage": 0,
    }
    assert pdf_outline_ranges("456.pdf", fields=fields, **kwargs) == {
        "CVPresent": None,
        "OtherPresent": None,
        "OtherFirstPage": None,
    }


def test_pdf_outline_ranges_confined_to_root(panel_pdf, tmp_path):
    with pytest.raises(PathEscapeError):
        pdf_outline_ranges("../outside.pdf", root=str(panel_pdf), sections=[])


def test_registered_for_compute():
    names = [f["name"] for f in Compute._compute_functions_list(Compute.__new__(Compute))]
    assert "pdf_outline_ranges" in names

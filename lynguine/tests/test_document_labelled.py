"""Tests for positional label/value reading from a PDF page."""

from __future__ import annotations

import pytest

from lynguine.access.documents import pdf_label_values
from lynguine.access.paths import PathEscapeError
from lynguine.assess.compute import Compute


def _label(page, x1, y, text):
    """Bold label right-aligned to ``x1`` with its baseline at ``y``."""
    fitz = pytest.importorskip("fitz")
    width = fitz.get_text_length(text, fontname="hebo", fontsize=9)
    page.insert_text((x1 - width, y), text, fontname="hebo", fontsize=9)


def _value(page, x0, y, text):
    page.insert_text((x0, y), text, fontname="helv", fontsize=9)


@pytest.fixture
def cover_pdf(tmp_path):
    """Two pages mimicking a two-column reference cover page; page 2 is not one."""
    fitz = pytest.importorskip("fitz")
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((25, 80), "Academic reference for Mx Test Person", fontsize=16)
    # Insert the right column first so plain text order interleaves columns.
    _label(page, 363, 163, "Job title")
    _value(page, 373, 163, "Reader")
    _label(page, 363, 183, "City")
    _value(page, 373, 183, "Exampleton")
    _label(page, 85, 163, "Name")
    _value(page, 95, 163, "Dr Ada Referee")
    _label(page, 85, 183, "Phone")
    _label(page, 110, 303, "Academic ranking")
    _value(page, 120, 303, "Among the top 5% in year")
    _value(page, 120, 322, "A cohort of about 80,")
    _value(page, 120, 332.3, "taught over three years.")
    _label(page, 110, 353, "Student potential")
    _value(page, 120, 353, "Outstanding independence of thought")
    _label(page, 378, 353, "Gates group")
    _value(page, 388, 353, "A team of people (e.g. staff or volunteers in")
    _value(page, 388, 363.3, "an organisation)")
    page.insert_text((40, 410), "Reference provided as uploaded file.", fontsize=11)
    doc.new_page().insert_text((25, 80), "Curriculum Vitae", fontsize=16)
    second = doc.new_page()
    second.insert_text((25, 80), "Academic reference for Mx Test Person", fontsize=16)
    _label(second, 85, 163, "Name")
    _value(second, 95, 163, "Prof Second Referee")
    files = tmp_path / "files"
    files.mkdir()
    doc.save(files / "app.pdf")
    doc.close()
    return files


LABELS = {
    "name": "Name",
    "jobTitle": "Job title",
    "city": "City",
    "phone": "Phone",
    "ranking": "Academic ranking",
    "potential": "Student potential:",
    "group": "Gates group",
}


def test_reads_values_beside_labels(cover_pdf):
    out = pdf_label_values(
        "app.pdf",
        page=1,
        labels=LABELS,
        notes={"rankingNote": "Academic ranking"},
        root=str(cover_pdf),
    )
    assert out == {
        "name": "Dr Ada Referee",
        "jobTitle": "Reader",
        "city": "Exampleton",
        "phone": None,
        "ranking": "Among the top 5% in year",
        "potential": "Outstanding independence of thought",
        "group": "A team of people (e.g. staff or volunteers in an organisation)",
        "rankingNote": "A cohort of about 80, taught over three years.",
    }


def test_expect_guards_wrong_page(cover_pdf):
    kwargs = dict(labels={"name": "Name"}, expect="^academic reference for",
                  missing="", root=str(cover_pdf))
    assert pdf_label_values("app.pdf", page=1, **kwargs) == {"name": "Dr Ada Referee"}
    assert pdf_label_values("app.pdf", page=2, **kwargs) == {"name": ""}


@pytest.mark.parametrize("page", [None, 0, float("nan"), 9, "", "x"])
def test_absent_page_gives_missing(cover_pdf, page):
    out = pdf_label_values(
        "app.pdf", page=page, labels={"name": "Name"}, missing="", root=str(cover_pdf)
    )
    assert out == {"name": ""}


@pytest.mark.parametrize(
    "page, occurrence, name",
    [(None, 1, "Dr Ada Referee"), (float("nan"), 2, "Prof Second Referee"),
     (0, 3, ""), (3, 1, "Prof Second Referee")],
)
def test_expect_finds_page_when_absent(cover_pdf, page, occurrence, name):
    out = pdf_label_values(
        "app.pdf", page=page, occurrence=occurrence, labels={"name": "Name"},
        expect="^Academic reference for", missing="", root=str(cover_pdf),
    )
    assert out == {"name": name}


def test_float_page_from_dataframe(cover_pdf):
    out = pdf_label_values("app.pdf", page=1.0, labels={"name": "Name"}, root=str(cover_pdf))
    assert out == {"name": "Dr Ada Referee"}


def test_note_missing_when_no_comment(cover_pdf):
    out = pdf_label_values(
        "app.pdf", page=1, labels={}, notes={"note": "Student potential"},
        missing="", root=str(cover_pdf),
    )
    assert out == {"note": ""}


def test_absent_file_is_none(cover_pdf):
    out = pdf_label_values(
        "nope.pdf", page=1, labels={"name": "Name"}, missing="", root=str(cover_pdf)
    )
    assert out == {"name": None}


def test_confined_to_root(cover_pdf):
    with pytest.raises(PathEscapeError):
        pdf_label_values("../x.pdf", page=1, labels={"name": "Name"}, root=str(cover_pdf))


def test_registered_for_compute():
    names = [f["name"] for f in Compute._compute_functions_list(Compute.__new__(Compute))]
    assert "pdf_label_values" in names

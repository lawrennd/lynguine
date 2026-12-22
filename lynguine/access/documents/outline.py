"""Page ranges of PDF sections from the document outline (bookmarks).

Bundled PDFs (e.g. admissions packs) often carry one bookmark per attached
document. :func:`pdf_outline_ranges` maps those bookmarks onto named
sections declared by the caller, so the ranges can be soft-filled by a
``refresh: false`` compute and corrected by hand afterwards.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from lynguine.access.paths import resolve_under_roots

from .pdf import _import_fitz

UNMATCHED_KEY = "unmatched"


def _norm(title: str) -> str:
    return " ".join(str(title).split()).lower()


def _compile_sections(sections: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for spec in sections:
        if "name" not in spec or "match" not in spec:
            raise ValueError(
                f"Each section needs 'name' and 'match' (got {spec!r})"
            )
        if spec["name"] == UNMATCHED_KEY:
            raise ValueError(f"Section name {UNMATCHED_KEY!r} is reserved")
        out.append(
            {
                "name": spec["name"],
                "match": re.compile(spec["match"], re.IGNORECASE),
                "merge": bool(spec.get("merge", False)),
            }
        )
    return out


def outline_ranges(
    toc: list[list[Any]],
    page_count: int,
    sections: list[dict[str, Any]],
    *,
    after: str | None = None,
    leading: str | None = None,
) -> dict[str, Any]:
    """Assign outline entries to sections and return their page ranges.

    Parameters
    ----------
    toc:
        Outline as ``[level, title, page]`` triples (PyMuPDF ``get_toc``),
        pages 1-based.
    page_count:
        Number of pages; the last section runs to this page.
    sections:
        Ordered list of ``{name, match, merge}``. ``match`` is a regex
        searched (case-insensitively) in the whitespace-normalised bookmark
        title. Each bookmark goes to the first section whose pattern matches
        and which is still empty. A section with ``merge: true`` also absorbs
        a matching bookmark that starts straight after its current range.
        Repeat a pattern under several names to split repeated documents
        (e.g. ``ref1`` and ``ref2``).
    after:
        If given, only bookmarks after the first one whose title matches
        this regex are considered (bookmarks before it, such as form
        subsections, are ignored).
    leading:
        If given, the pages before the first considered bookmark are
        returned under this section name.

    Returns
    -------
    dict
        ``{name: {"first": int, "last": int}}`` for every declared section
        (``None`` bounds when absent), plus ``"unmatched"``: a list of
        ``{"title", "first", "last"}`` for bookmarks that were not assigned.
        Unmatched bookmarks still end the preceding section.
    """
    compiled = _compile_sections(sections)
    entries = [(str(t), int(p)) for _, t, p in toc]
    if after is not None:
        after_re = re.compile(after, re.IGNORECASE)
        start = next(
            (i for i, (t, _) in enumerate(entries) if after_re.search(_norm(t))),
            None,
        )
        entries = [] if start is None else entries[start + 1 :]
    entries.sort(key=lambda e: e[1])

    result: dict[str, Any] = {
        spec["name"]: {"first": None, "last": None} for spec in compiled
    }
    if leading is not None:
        first_bookmark = entries[0][1] if entries else page_count + 1
        result[leading] = (
            {"first": 1, "last": first_bookmark - 1}
            if first_bookmark > 1
            else {"first": None, "last": None}
        )
    unmatched: list[dict[str, Any]] = []

    for i, (title, first) in enumerate(entries):
        last = entries[i + 1][1] - 1 if i + 1 < len(entries) else page_count
        last = max(last, first)
        norm_title = _norm(title)
        target = None
        for spec in compiled:
            if not spec["match"].search(norm_title):
                continue
            current = result[spec["name"]]
            if current["first"] is None:
                target = spec["name"]
                result[target] = {"first": first, "last": last}
                break
            if spec["merge"] and current["last"] + 1 == first:
                target = spec["name"]
                current["last"] = last
                break
        if target is None:
            unmatched.append({"title": title, "first": first, "last": last})

    result[UNMATCHED_KEY] = unmatched
    return result


def pdf_outline_ranges(
    path: str,
    *,
    sections: list[dict[str, Any]],
    after: str | None = None,
    leading: str | None = None,
    section: str | None = None,
    bound: str = "first",
    missing: Any = None,
    root: str | None = None,
    fields: dict[str, str] | None = None,
) -> Any:
    """Compute helper: section page ranges from a PDF's bookmarks.

    Without ``section`` returns the full :func:`outline_ranges` dict. With
    ``section`` returns that section's ``bound`` (``first`` or ``last``)
    page as an int, or ``missing`` when the section is absent, so each range
    field can be soft-filled directly. Set ``missing: 0`` where 0 means
    "no such section", so a ``refresh: false`` compute stores a value
    rather than retrying an empty field.

    With ``fields`` (a mapping of output column to ``"section.bound"``,
    e.g. ``{CVFirstPage: cv.first}``) returns a flat ``{column: page}``
    dict, so one compute with a list ``field`` fills every range column.
    ``section`` and ``bound`` are ignored in this form. A ``present`` bound
    (``{GatesRefPresent: gatesRef.present}``) gives ``True``/``False`` for
    whether the section was found; ``missing`` does not apply to it.

    A PDF that does not exist yet returns ``None`` (not ``missing``), so a
    ``refresh: false`` field stays empty and is filled once the file is
    downloaded. With ``fields`` that is ``None`` for every column.

    YAML sketch::

        - field: CVFirstPage
          function: pdf_outline_ranges
          refresh: false
          row_args:
            path: applicationPdf
          args:
            root: ../files
            after: "^application form$"
            leading: form
            sections:
              - {name: cv, match: "^cv$"}
            section: cv
            bound: first
    """
    targets: dict[str, tuple[str, str]] = {}
    if fields is not None:
        for column, spec in fields.items():
            sec, _, bnd = str(spec).rpartition(".")
            if not sec or bnd not in ("first", "last", "present"):
                raise ValueError(
                    f"fields[{column!r}] must be 'section.first', "
                    f"'section.last' or 'section.present' (got {spec!r})"
                )
            targets[column] = (sec, bnd)
    elif bound not in ("first", "last"):
        raise ValueError(f"bound must be 'first' or 'last' (got {bound!r})")
    if root is not None:
        p = Path(path)
        if not p.is_absolute():
            path = str(Path(root) / p)
        path = str(
            resolve_under_roots(path, [str(Path(root).expanduser().resolve())])
        )
    if not Path(path).is_file():
        return {column: None for column in targets} if fields is not None else None

    fitz = _import_fitz()
    doc = fitz.open(path)
    try:
        ranges = outline_ranges(
            doc.get_toc(),
            doc.page_count,
            sections,
            after=after,
            leading=leading,
        )
    finally:
        doc.close()

    def pick(sec: str, bnd: str) -> Any:
        if sec not in ranges or sec == UNMATCHED_KEY:
            raise ValueError(f"Unknown section {sec!r}")
        if bnd == "present":
            return ranges[sec]["first"] is not None
        value = ranges[sec][bnd]
        return missing if value is None else value

    if fields is not None:
        return {column: pick(sec, bnd) for column, (sec, bnd) in targets.items()}
    if section is None:
        return ranges
    return pick(section, bound)

"""``form_fields`` engine — structured key/value extraction from form-like PDFs.

Algorithms live here; form-type labels, section bounds, and aliases come
from YAML strategy ``params`` (CIP-0013). Strategy ids name the form layout
(``labeled_kv_form.v1``, or an application's own strategy file), not a
funder. ``params.patterns`` adds named regex fields for either layout.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from ..errors import DocumentSegmentError
from ..model import Document
from ..unit import Unit

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_DAY_MON_YEAR_RE = re.compile(
    r"(?P<day>\d{1,2})\s+(?P<mon>[A-Za-z]{3,9})\s+(?P<year>\d{4})"
)
_CAM_TERM_RE = re.compile(r"\((?P<term>MT|LT|ET)\s*(?P<year>\d{4})\)", re.I)

_DEFAULT_NAME_LINE = re.compile(
    r"^(?P<family>[A-Za-z][A-Za-z' -]+),\s*"
    r"(?P<title>Mr|Ms|Mrs|Miss|Mx|Dr)\s+"
    r"(?P<given>.+)$"
)
_DEFAULT_COURSE = re.compile(
    r"(?P<award>MPhil|PhD)\s+in\s+(?P<title>.+?)(?:\s*\((?P<code>[A-Z0-9]+)\))?\s*$",
    re.I | re.M,
)


def _joined_pages(document: Document) -> str:
    """Join page texts with newlines for line-oriented form matching."""
    return "\n".join(page.text for page in document.pages)


def _norm_person_case(s: str) -> str:
    """Title-case shouted tokens; leave mixed ordinary case alone."""
    s = s.strip()
    if not s:
        return s
    parts = []
    for word in s.split():
        letters = [c for c in word if c.isalpha()]
        if letters and sum(c.isupper() for c in letters) / len(letters) > 0.85:
            parts.append(word.title())
        else:
            parts.append(word)
    return " ".join(parts)


def _to_iso_date(text: str | None, month_aliases: dict[str, str]) -> str | None:
    if not text:
        return None
    m = _DAY_MON_YEAR_RE.search(text.strip())
    if not m:
        return None
    day = int(m.group("day"))
    mon_raw = m.group("mon")
    year = int(m.group("year"))
    mon = month_aliases.get(mon_raw.lower(), mon_raw[:3].title())
    for fmt in ("%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(f"{day} {mon} {year}", fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _parse_start_date(
    raw: str | None, month_aliases: dict[str, str]
) -> dict[str, str | None]:
    if not raw:
        return {
            "course_start_date": None,
            "course_start_term": None,
            "course_start_raw": None,
        }
    raw = raw.strip()
    term = None
    tm = _CAM_TERM_RE.search(raw)
    if tm:
        term = f"{tm.group('term').upper()} {tm.group('year')}"
    return {
        "course_start_date": _to_iso_date(raw, month_aliases),
        "course_start_term": term,
        "course_start_raw": raw,
    }


def _section_after(text: str, start_pat: str, end_pats: list[str]) -> str | None:
    start = re.search(start_pat, text, flags=re.I | re.M)
    if not start:
        return None
    rest = text[start.end() :]
    end_at = len(rest)
    for ep in end_pats:
        m = re.search(ep, rest, flags=re.I | re.M)
        if m:
            end_at = min(end_at, m.start())
    return rest[:end_at]


def _label_value(page0: str, label: str, until: list[str] | None = None) -> str | None:
    """Match ``Label <value>`` until optional stop tokens or end of line/block."""
    until = until or []
    stop = "|".join(re.escape(u) for u in until) if until else r"\n"
    if until:
        pat = rf"{re.escape(label)}\s+(.+?)(?:\s+(?:{stop})|\n|$)"
    else:
        pat = rf"{re.escape(label)}\s+(.+?)(?:\n|$)"
    m = re.search(pat, page0, flags=re.I | re.M)
    return m.group(1).strip() if m else None


def parse_name_from_page0(page0: str, name_line_re: re.Pattern[str]) -> dict[str, Any]:
    hits = []
    for line in page0.splitlines():
        line = line.strip()
        m = name_line_re.match(line)
        if not m:
            continue
        family_raw = m.group("family")
        given_raw = m.group("given").strip()
        if re.search(r"(?i)\b(mphil|phd|computer science)\b", given_raw):
            continue
        hits.append(
            {
                "family_raw": family_raw,
                "given_raw": given_raw,
                "title": m.group("title"),
                "family": _norm_person_case(family_raw),
                "given": _norm_person_case(given_raw),
            }
        )
    if not hits:
        return {
            "family": None,
            "given": None,
            "title": None,
            "family_raw": None,
            "given_raw": None,
            "name_parse_ok": False,
        }
    best = hits[0]
    best["name_parse_ok"] = True
    best["name_line_count"] = len(hits)
    return best


def parse_header(page0: str, params: dict[str, Any]) -> dict[str, Any]:
    labels = params.get("labels") or {}
    month_aliases = {
        str(k).lower(): str(v) for k, v in (params.get("month_aliases") or {}).items()
    }
    name_re = _DEFAULT_NAME_LINE
    course_re = _DEFAULT_COURSE
    if params.get("name_line_pattern"):
        name_re = re.compile(params["name_line_pattern"])
    if params.get("course_pattern"):
        course_re = re.compile(params["course_pattern"], re.I | re.M)

    name = parse_name_from_page0(page0, name_re)
    course = course_re.search(page0)
    course_full = award = title = code = None
    if course:
        award = course.group("award")
        title = course.group("title").strip()
        title = re.sub(r"(?i)\s*course\s*$", "", title).strip()
        code = course.groupdict().get("code")
        course_full = course.group(0).strip()
        course_full = re.sub(r"(?i)\s*course\s*$", "", course_full).strip()

    submitted_raw = _label_value(
        page0,
        labels.get("date_submitted", "Date submitted"),
        until=["Mode of study"],
    )
    start = _parse_start_date(
        _label_value(
            page0,
            labels.get("course_start_date", "Course start date"),
            until=["PUF"],
        ),
        month_aliases,
    )

    if title and start["course_start_term"]:
        title = re.sub(
            r",?\s*(Michaelmas|Lent|Easter)\s+Term\s+\d{4}\s*$",
            "",
            title,
            flags=re.I,
        ).strip()
        if course_full:
            course_full = re.sub(
                r",?\s*(Michaelmas|Lent|Easter)\s+Term\s+\d{4}\s*$",
                "",
                course_full,
                flags=re.I,
            ).strip()

    app_label = labels.get("application_number", "Application Number:")
    usn_label = labels.get("usn", "USN:")
    app_m = re.search(rf"{re.escape(app_label)}\s*(\d+)", page0, re.I)
    usn_m = re.search(rf"{re.escape(usn_label)}\s*(\d+)", page0, re.I)

    return {
        **name,
        "application_number": app_m.group(1) if app_m else None,
        "usn": usn_m.group(1) if usn_m else None,
        "award": award,
        "course_title": title,
        "course_code": code,
        "course": course_full,
        "date_submitted": _to_iso_date(submitted_raw, month_aliases),
        "date_submitted_raw": submitted_raw,
        "mode_of_study": _label_value(
            page0, labels.get("mode_of_study", "Mode of study"), until=["Course start"]
        ),
        **start,
        "nationality": _label_value(
            page0,
            labels.get("nationality", "Nationality"),
            until=["Country of birth"],
        ),
        "fee_status": _label_value(
            page0, labels.get("fee_status", "Estimated fee status")
        ),
    }


def parse_contact(full_text: str, params: dict[str, Any]) -> dict[str, Any]:
    contact_cfg = params.get("contact") or {}
    personal_start = contact_cfg.get("personal_section", r"^Personal Information\s*$")
    personal_ends = contact_cfg.get(
        "personal_end",
        [r"^Referee Details\s*$", r"^Research\s*$", r"^Academic History\s*$"],
    )
    contact_start = contact_cfg.get("contact_section", r"^Contact\s*$")
    contact_ends = contact_cfg.get(
        "contact_end",
        [
            r"^Home address\s*$",
            r"^Immigration\s*$",
            r"^Language\s*$",
            r"^Funding\s*$",
            r"^Referee Details\s*$",
            r"^Research\s*$",
        ],
    )
    address_stop = contact_cfg.get(
        "address_stop_prefixes",
        [
            "Home address",
            "Email",
            "Telephone",
            "Mobile",
            "Phone",
            "Valid until",
            "Immigration",
            "Language",
            "Funding",
            "Referee",
        ],
    )
    referee_heading = contact_cfg.get("referee_section", r"^Referee Details\s*$")

    personal = _section_after(full_text, personal_start, personal_ends)
    region = personal if personal else full_text
    ref = re.search(referee_heading, region, flags=re.I | re.M)
    if ref:
        region = region[: ref.start()]

    contact = _section_after(region, contact_start, contact_ends)
    blob = contact if contact else region

    email = None
    m = re.search(r"(?im)^Email\s+(\S+@\S+)\s*$", blob)
    if m:
        email = m.group(1).strip()
    else:
        m = re.search(r"(?im)^Email\s*$", blob)
        if m:
            after = blob[m.end() :]
            for line in after.splitlines():
                line = line.strip()
                if not line:
                    continue
                em = EMAIL_RE.search(line)
                if em:
                    email = em.group(0)
                break
        if email is None:
            found = EMAIL_RE.findall(blob)
            email = found[0] if found else None

    address_lines: list[str] = []
    lines = blob.splitlines()
    stop_pat = r"^(?:" + "|".join(re.escape(p) for p in address_stop) + r")\b"
    for i, line in enumerate(lines):
        if re.match(r"(?i)^Contact address\b", line.strip()):
            rest = re.sub(r"(?i)^Contact address\s*", "", line.strip())
            if rest:
                address_lines.append(rest)
            for cont in lines[i + 1 :]:
                cont_s = cont.strip()
                if not cont_s:
                    break
                if re.match(stop_pat, cont_s, flags=re.I):
                    break
                if EMAIL_RE.search(cont_s):
                    break
                address_lines.append(cont_s)
            break

    referee_emails: list[str] = []
    for m in re.finditer(
        rf"(?im){referee_heading}([\s\S]*?)(?={referee_heading}|\Z)",
        full_text,
    ):
        block = m.group(1)
        cut = re.search(
            r"(?im)^(Personal Information|Research Experience|Curriculum Vitae|"
            r"Supporting Documents|Academic History)\s*$",
            block,
        )
        if cut:
            block = block[: cut.start()]
        referee_emails.extend(EMAIL_RE.findall(block))
    referee_emails = sorted(set(referee_emails))

    all_emails = sorted(set(EMAIL_RE.findall(full_text)))
    referee_only = [e for e in referee_emails if e != email]
    contact_emails = EMAIL_RE.findall(blob)

    return {
        "email": email,
        "contact_address": ", ".join(address_lines) if address_lines else None,
        "emails_all": all_emails,
        "emails_referee": referee_only,
        "email_ambiguous": len(set(contact_emails)) > 1,
    }


def parse_colon_header(text: str, params: Mapping[str, Any]) -> dict[str, Any]:
    """Parse ``Label: value`` header lines listed in ``params['colon_header']``.

    Each mapping value is the label as it appears on the page, including a
    trailing colon when the source uses one (for example ``ID/Ref:``). If the
    value is not on the same line, the next non-empty line is used.
    """
    labels = params.get("colon_header") or {}
    if not isinstance(labels, dict):
        return {}
    text = text or ""
    lines = [ln.strip() for ln in text.splitlines()]
    out: dict[str, Any] = {}
    for field, prefix in labels.items():
        key = str(field)
        if not prefix:
            out[key] = None
            continue
        prefix_s = str(prefix)
        val = _label_value(text, prefix_s)
        if val is None:
            bare = prefix_s.rstrip(":").strip()
            label_re = re.compile(rf"^{re.escape(bare)}\s*:?\s*$", re.I)
            for i, ln in enumerate(lines):
                if not label_re.match(ln):
                    continue
                nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
                val = nxt or None
                break
        out[key] = val
    return out


def parse_labeled_section(
    text: str,
    params: Mapping[str, Any],
    *,
    start: str,
    end: str | list[str] | None,
    field_map: Mapping[str, str],
    join_values: bool = True,
) -> dict[str, Any]:
    """Pair consecutive label/value lines inside a named section.

    *field_map* maps output field names to the label text on the page
    (``given: First Name``). Empty labels whose next line is another known
    label are stored as ``None``. When *join_values* is true (default),
    non-label lines are joined with a space until the next known label
    (wrapped departments, addresses). When false, only the first non-empty
    line is kept so help-text after a scalar (duration, visit count) is
    not swallowed.
    """
    del params  # YAML-driven; reserved for future section options
    out: dict[str, Any] = {str(k): None for k in field_map}
    if not start or not field_map:
        return out
    end_pats = [end] if isinstance(end, str) else list(end or [])
    section = _section_after(text or "", start, end_pats) or ""
    labels_to_field = {
        str(lab).casefold(): str(fld) for fld, lab in field_map.items() if lab
    }

    def _field_for(line: str) -> str | None:
        return labels_to_field.get(line.casefold())

    lines = [ln.strip() for ln in section.splitlines()]
    i = 0
    while i < len(lines):
        field = _field_for(lines[i])
        if field is None:
            i += 1
            continue
        i += 1
        chunks: list[str] = []
        while i < len(lines):
            nxt = lines[i]
            if _field_for(nxt) is not None:
                break
            if nxt:
                if not join_values and chunks:
                    i += 1
                    continue
                chunks.append(nxt)
            i += 1
        out[field] = " ".join(chunks) if chunks else None
    return out


def _extract_labeled_form(document: Document, params: dict[str, Any]) -> dict[str, Any]:
    """Colon-header + labelled-section extraction (grant PDFs, CIP-0013)."""
    page0 = document.pages[0].text if document.pages else ""
    full = _joined_pages(document)
    out: dict[str, Any] = {}
    out.update(parse_colon_header(page0 or full, params))
    for section in params.get("sections") or []:
        if not isinstance(section, dict):
            continue
        fmap = section.get("fields") or {}
        if not isinstance(fmap, dict) or not fmap:
            continue
        out.update(
            parse_labeled_section(
                full,
                params,
                start=str(section.get("start") or ""),
                end=section.get("end"),
                field_map=fmap,
                join_values=bool(section.get("join_values", True)),
            )
        )
    month_aliases = {
        str(k).lower(): str(v)
        for k, v in (params.get("month_aliases") or {}).items()
    }
    for field in params.get("date_fields") or []:
        key = str(field)
        if key in out and out[key]:
            out[key] = _to_iso_date(str(out[key]), month_aliases)
    for field in params.get("title_case_fields") or []:
        key = str(field)
        if key in out and isinstance(out[key], str):
            out[key] = _norm_person_case(out[key])
    return out


def _is_labeled_kv_layout(params: Mapping[str, Any]) -> bool:
    """True when params select consecutive-line labelled extraction."""
    layout = str(params.get("layout") or "").casefold().replace("-", "_")
    if layout in {"labeled_kv", "labelled_kv"}:
        return True
    return bool(params.get("colon_header") or params.get("sections"))


def extract_fields(document: Document, params: dict[str, Any]) -> dict[str, Any]:
    """Return structured form fields for *document* using *params*."""
    params = params or {}
    if _is_labeled_kv_layout(params):
        fields = _extract_labeled_form(document, params)
    else:
        page0 = document.pages[0].text if document.pages else ""
        header = parse_header(page0, params)
        contact = parse_contact(_joined_pages(document), params)
        fields = {**header, **contact}
    patterns = params.get("patterns")
    if patterns:
        extra = parse_patterns(_joined_pages(document), patterns)
        clash = sorted(set(extra) & set(fields))
        if clash:
            raise DocumentSegmentError(
                f"form_fields patterns reuse built-in field names: {', '.join(clash)}"
            )
        fields.update(extra)
    return fields


def _pattern_value(match: re.Match[str]) -> str:
    raw = match.group(1) if match.re.groups else match.group(0)
    return (raw or "").strip()


def parse_patterns(text: str, patterns: Mapping[str, Any]) -> dict[str, Any]:
    """Return one field per named regex in *patterns*, searched over *text*.

    Each value is a regex string, or a mapping with ``pattern`` plus optional
    ``all`` (list of every match) and ``ignore_case``. The first capture group
    is returned when the regex has one, otherwise the whole match. No match
    gives ``None`` (``[]`` when ``all``).
    """
    if not isinstance(patterns, Mapping):
        raise DocumentSegmentError(
            "form_fields 'patterns' must map field names to regexes"
        )
    out: dict[str, Any] = {}
    for name, spec in patterns.items():
        if isinstance(spec, str):
            spec = {"pattern": spec}
        if not isinstance(spec, Mapping) or not isinstance(spec.get("pattern"), str):
            raise DocumentSegmentError(
                f"form_fields pattern {name!r} needs a regex string or a 'pattern' key"
            )
        flags = re.M | (re.I if spec.get("ignore_case") else 0)
        try:
            rx = re.compile(spec["pattern"], flags)
        except re.error as exc:
            raise DocumentSegmentError(
                f"form_fields pattern {name!r} is not a valid regex: {exc}"
            ) from exc
        if spec.get("all"):
            out[str(name)] = [_pattern_value(m) for m in rx.finditer(text)]
        else:
            m = rx.search(text)
            out[str(name)] = _pattern_value(m) if m else None
    return out


class FormFieldsEngine:
    """Emit one ``form_fields`` unit per document (fields in ``extras``)."""

    name = "form_fields"

    def run(
        self,
        document: Document,
        params: dict[str, Any],
        *,
        strategy_id: str,
        aspects: tuple[str, ...],
    ) -> list[Unit]:
        aspect = "form_fields" if "form_fields" in aspects else aspects[0]
        fields = extract_fields(document, params or {})
        stem = Path(document.path).name
        summary_parts = [
            fields.get("family") or "",
            fields.get("given") or "",
            fields.get("application_number") or fields.get("application_id") or "",
        ]
        text = " ".join(p for p in summary_parts if p).strip()
        extras = {
            **fields,
            "segment_engine": self.name,
            "form_fields": fields,
        }
        return [
            Unit(
                unit_id=f"{stem}::form0",
                text=text,
                segment_strategy=strategy_id,
                aspect=aspect,
                chunk_index=0,
                word_count=len(text.split()) if text else 0,
                chunking_method="form_fields",
                was_truncated=False,
                source_path=document.path,
                extras=extras,
            )
        ]

---
id: "2027-01-02_pdf-text-access-function"
title: "Let a configuration read the text of a PDF"
status: "Proposed"
priority: "Medium"
created: "2027-01-02"
last_updated: "2027-01-02"
category: "features"
related_cips: ["0013", "0021", "0034", "0044"]
owner: "Neil Lawrence"
dependencies: ["2026-12-29_declare-access-function-effects"]
tags:
- backlog
- access
- documents
- pdf
---

# Task: Let a configuration read the text of a PDF

## Description

A configuration can take references, form fields, front matter and outline pages from a PDF, but not
simply its text. People need this to pass a document to a function such as `llm_complete`.

referia has `pdf_extract_text` in `referia/util/text.py`. Configurations have not been able to call it
since referia's CIP-0028, so each study has to write its own function in `_compute/` and run with the
development profile. It also uses a second PDF library, pdfminer.

The function belongs here and not in vongole. lynguine reads files, and vongole's CIP-0007 sends
functions that need file readers to lynguine. `read_pdf` already does most of the work.

## Proposed function

`pdf_text(path, *, start_page=None, end_page=None, max_chars=None, root=None)` returns a string. It
is a thin function over `read_pdf`, next to `pdf_outline_ranges`, and uses `path` and `root` in the
same way.

## Acceptance Criteria

- [ ] A configuration can call `pdf_text` under the `restricted` profile
- [ ] `start_page` and `end_page` count from 1 and include both ends. Either can be left out
- [ ] Page numbers can be floats or numeric strings, as review data holds them. An empty one counts as
      not given
- [ ] A range with no pages in the file gives no text and a warning, never the whole document
- [ ] `max_chars` limits the length, and the text says that it was cut
- [ ] With `root`, a path outside that folder is refused
- [ ] A PDF that does not exist yet gives `None`, as in `pdf_outline_ranges`, so that the field is
      filled once the file arrives
- [ ] A scan, or a file with little text, is not silently treated as an empty document
- [ ] It declares `read-io` and never runs in threads, because PyMuPDF does not support them
- [ ] Tests make their own small PDFs

## To decide

- **Whether `root` is required.** `pdf_outline_ranges` opens any path when it is left out. That matters
  more here, because the text may be sent to an outside service.
- **What a scan gives:** an error, or no text and a warning.

## Implementation Notes

- The tests in referia for `pdf_extract_text` cover the page range and can be adapted.
- PyMuPDF can order and space text differently from pdfminer. Compare the two on some real documents
  before referia changes over, because LLM results depend on the text.

## Afterwards, in referia

Separate tasks, once a lynguine release has this:

- Make `pdf_extract_text` a thin wrapper, and drop pdfminer if nothing else uses it.
- Shorten `docs/llm_pdf_review.md`, which would no longer need `_compute/` to read the text.

Not included: `pdf_extract_comments`, which runs the external program `pdfannots`.

## Related

- REQ-000D: Document structure and aspect extraction from PDF and DOCX
- CIP-0013: PDF and DOCX readers
- vongole CIP-0007: what belongs in vongole

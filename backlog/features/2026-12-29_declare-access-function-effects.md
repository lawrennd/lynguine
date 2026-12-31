---
id: "2026-12-29_declare-access-function-effects"
title: "Declare the effects of lynguine's own compute functions, without running PDF code in threads"
status: "Proposed"
priority: "Medium"
created: "2026-12-29"
last_updated: "2026-12-30"
category: "features"
related_cips: ["0034", "0044"]
owner: "Neil Lawrence"
dependencies: []
tags:
- backlog
- compute
- effects
- concurrency
---

# Task: Declare the effects of lynguine's own compute functions

## Description

Functions from vongole say what they do through an `effect`, such as `pure` or `external`. The
ten functions in `Compute._access_compute_functions_list` say nothing. A caller cannot tell a
harmless one from one nobody has checked.

This matters now because referia is to show people which steps of a run have unknown effects
(its task `2026-12-28_preview-undercounts-external-calls`). Until they are declared, ordinary
studies will show `render_liquid` and `today` as unknown.

**An effect also decides what may run in threads.** `_is_parallel_safe` allows `external` and
`read-io` functions on worker threads. Six of the ten can open PDFs, so `read-io` is the honest
declaration, but it would let referia call them in parallel. They use PyMuPDF, whose
[documentation](https://pymupdf.readthedocs.io/en/latest/recipes-multiprocessing.html) says it
does not support multiple threads, and that using them may give wrong results or crash Python.

CIP-0034 gave PDF parsing as an example of a slow read that threads could help, and left
declaring these functions for a later change. That change needs a way to say "reads files, but
one at a time".

## Proposed declarations

From reading the code. Confirm each one when implementing.

| Function | Effect | May run in threads |
|---|---|---|
| `document_segment` | `read-io` | No: PyMuPDF |
| `extract_references` | `read-io` | No: PyMuPDF |
| `extract_form_fields` | `read-io` | No: PyMuPDF |
| `extract_paper_frontmatter` | `read-io` | No: PyMuPDF |
| `pdf_outline_ranges` | `read-io` | No: PyMuPDF |
| `pdf_label_values` | `read-io` | No: PyMuPDF |
| `split_paragraph_units` | `pure` | No, as for all `pure` functions |
| `audit_extract_anonymisation` | `pure` | No, as for all `pure` functions |
| `render_liquid` | `pure`, once its `date` filter stops reading the clock | No, as for all `pure` functions |
| `today` | none | No |

`today` is being retired (CIP-0044), because a compute function in lynguine must depend only on its
input. No effect class covers the clock, and it does not need one. It declares nothing, and is the
only exception.

`render_liquid` reads the clock for `"now"`, `"today"` and incomplete dates. Until those are
refused, `pure` is not quite true. Declare it anyway, with a comment that says so: `pure` functions
do not run in threads, and no `deterministic` claim is made until then.

## Acceptance Criteria

- [ ] A registry entry can say that it must not run in threads, whatever its effect
- [ ] That setting can only prevent threading. It cannot allow it for a function whose effect does not
- [ ] Entries without the setting behave as they do now, including those from vongole
- [ ] All of them except `today` declare an effect, and a test fails if an access function is added without one
- [ ] None of the ten has `parallel_safe` true in its plan
- [ ] Results and run order do not change for existing flows
- [ ] `docs/compute_framework.md` and the comment on `POOLABLE_EFFECTS` explain the setting, and the document no longer says that access functions declare no effect

## Implementation Notes

- Add the setting in the same change as the declarations, or before it. Declaring `read-io`
  first would turn on threading for PDFs.
- A key on the registry entry, for example `"thread_safe": False`, checked in
  `_is_parallel_safe`, is enough.
- A function from a project or from vongole that uses PyMuPDF and declares `read-io` has the same
  problem. It would need the same setting in vongole's `Spec`, which is separate work.
- `render_liquid` is `pure` only while its environment cannot load other templates and its
  filters do no reading or fetching. Check both.

## Related

- CIP: 0034
- CIP: 0044, which registers these functions with vongole using the effects settled here
- vongole CIP-000F asks for lynguine's access functions to be declared, so that a pipeline's
  properties can be worked out

## Progress Updates

### 2026-12-29

Found while writing the referia task on run previews.

### 2026-12-30

`today` no longer needs an effect, and the note on `render_liquid` changed, after CIP-0044 adopted
the rule that these functions depend only on their input.

---
id: "2026-12-28_cip0042-access-util-types"
title: "CIP-0042: Clear the type errors in access/, flow/ and util/"
status: "Completed"
priority: "Medium"
created: "2026-12-28"
last_updated: "2026-12-28"
category: "infrastructure"
related_cips: ["0042"]
github_prs: [186]
owner: "Neil D. Lawrence"
dependencies:
- "2026-12-28_cip0042-security-types"
tags:
- backlog
- cip0042
- typing
---

# Task: CIP-0042 — types in `access/`, `flow/` and `util/`

> **Note**: Backlog tasks are DOING the work defined in CIPs (HOW).

## Description

Nine files in `access/` and `util/` were exempt from ty, with 25 findings between them.
`flow/` had none. Clear them and remove the exemptions.

## Acceptance Criteria

- [x] No file in `access/`, `flow/` or `util/` is exempt from ty
- [x] No other work is open on `access/io.py`
- [x] The findings are cleared without changing behaviour
- [x] The lynguine suite passes, and the referia suite passes against this branch

## Implementation Notes

- `finalize_data` is declared to take an `Interface` or a dictionary. Most callers pass a
  dictionary.
- `access/_stack.py` and `access/_tabular.py` import pandas for their annotations only. The
  code still uses `_facade().pd`, so that patches on the facade apply (CIP-0030).
- `get_svn_version` returns a dictionary, or an empty list if there are no details. It was
  declared to return text.

## Related

- CIP: 0042 (step 4)
- Bugs fixed alongside: `2026-12-27_gsheet-ignores-dtypes`,
  `2026-12-27_convert-year-iso-full-dates`
- Bug found: `2026-12-28_gsheet-repeated-headings`

## Progress Updates

### 2026-12-28

lynguine: 2,129 passed, 2 skipped. referia against this branch: 2,335 passed, no failures.

### 2026-12-28 (CI)

PR 186 passes CI and is merged.

---
id: "2026-12-27_from-dict-and-dot-always-fail"
title: "CustomDataFrame.from_dict and dot fail on every call"
status: "Completed"
priority: "Medium"
created: "2026-12-27"
last_updated: "2026-12-27"
category: "bugs"
related_cips: ["0042"]
github_prs: [177]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- assess
- typing
---

# Bug: `from_dict` and `dot` fail on every call

## Description

ty reports two calls in `assess/base.py` that do not match the method they call. Both
were reproduced on a `CustomDataFrame`:

| Call | Problem | Result |
|---|---|---|
| `CustomDataFrame.from_dict({"a": [1]})` | calls `from_pandas` without `colspecs` | `TypeError` |
| `a.dot(b)` and `a @ b` | `dot` calls itself, not the pandas method | `TypeError` |

## Acceptance Criteria

- [x] `from_dict` returns a frame, with the same default `colspecs` as the constructor
- [x] `dot` and `@` return the same values as pandas
- [x] Each has a test that fails before the fix

## Related

- CIP: 0042
- Backlog: `2026-12-27_cip0042-ty-gate`, `2026-12-27_unfinished-filter-and-compute-views`

## Progress Updates

### 2026-12-27

Task created from ty's findings, and both failures reproduced.

### 2026-12-27 (fix)

`from_pandas` now defaults `colspecs` to `None`, as the constructor does, and `dot` calls
the pandas method. The four new tests failed before the change and pass after it.

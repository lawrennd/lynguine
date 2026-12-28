---
id: "2026-12-27_convert-year-iso-full-dates"
title: "convert_year_iso fails on full dates"
status: "Completed"
priority: "Low"
created: "2026-12-27"
last_updated: "2026-12-28"
category: "bugs"
related_cips: ["0042"]
github_prs: [186]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- util
---

# Bug: `convert_year_iso` fails on full dates

## Description

`convert_year_iso` in `util/dataframe.py` should accept a year or a date such as
`"2020-03-04"`. The date raises `ValueError`. The code tries `int(field)` first and catches
`TypeError`, but `int` raises `ValueError` for a string it cannot read, so the date is
never tried.

## Acceptance Criteria

- [x] `"2020-03-04"` converts to that date
- [x] A string that is neither a year nor a date still raises `ValueError`
- [x] Both have tests

## Related

- CIP: 0042

## Progress Updates

### 2026-12-27

Found while clearing `F841`, and reproduced. Not fixed.

### 2026-12-28

The date is now tried when the text is not a year. The new test failed before the fix.

### 2026-12-28 (CI)

PR 186 passes CI and is merged.

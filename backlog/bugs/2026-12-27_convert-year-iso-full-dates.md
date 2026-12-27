---
id: "2026-12-27_convert-year-iso-full-dates"
title: "convert_year_iso fails on full dates"
status: "Proposed"
priority: "Low"
created: "2026-12-27"
last_updated: "2026-12-27"
category: "bugs"
related_cips: ["0042"]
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

- [ ] `"2020-03-04"` converts to that date
- [ ] A string that is neither a year nor a date still raises `ValueError`
- [ ] Both have tests

## Related

- CIP: 0042

## Progress Updates

### 2026-12-27

Found while clearing `F841`, and reproduced. Not fixed.

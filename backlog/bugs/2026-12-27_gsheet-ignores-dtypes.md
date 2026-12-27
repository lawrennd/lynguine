---
id: "2026-12-27_gsheet-ignores-dtypes"
title: "read_gsheet ignores declared dtypes"
status: "Proposed"
priority: "Medium"
created: "2026-12-27"
last_updated: "2026-12-27"
category: "bugs"
related_cips: ["0042", "0024"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- access
- gsheets
---

# Bug: `read_gsheet` ignores declared dtypes

## Description

`read_gsheet` in `access/_gsheet.py` reads `dtypes` from the details and then does not use
them. A column declared as `int` comes back as text, with no warning. `read_csv` and
`read_excel` apply the same declaration.

## Acceptance Criteria

- [ ] Declared dtypes are applied, or `read_gsheet` says clearly that it does not
      support them
- [ ] A test covers a declared `int` column

## Implementation Notes

`extract_dtypes` is still called, because it rejects an invalid declaration. Check whether
CIP-0024 already applies declared dtypes later, when the sheet is read through a flow.

## Related

- CIP: 0042, 0024

## Progress Updates

### 2026-12-27

Found while clearing `F841`, and reproduced by calling `read_gsheet` with a mocked sheet.
Not fixed.

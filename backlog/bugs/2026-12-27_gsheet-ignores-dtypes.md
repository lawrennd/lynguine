---
id: "2026-12-27_gsheet-ignores-dtypes"
title: "read_gsheet ignores declared dtypes"
status: "Completed"
priority: "Medium"
created: "2026-12-27"
last_updated: "2026-12-28"
category: "bugs"
related_cips: ["0042", "0024"]
github_prs: [186]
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

- [x] Declared dtypes are applied, or `read_gsheet` says clearly that it does not
      support them
- [x] A test covers a declared `int` column

## Implementation Notes

`extract_dtypes` is still called, because it rejects an invalid declaration. Check whether
CIP-0024 already applies declared dtypes later, when the sheet is read through a flow.

## Related

- CIP: 0042, 0024

## Progress Updates

### 2026-12-27

Found while clearing `F841`, and reproduced by calling `read_gsheet` with a mocked sheet.
Not fixed.

### 2026-12-28

Fixed. `read_gsheet` now applies `dtypes`, in either form. In a declared column a blank cell
is missing, and `TRUE` and `FALSE` are booleans. A cell that does not match raises
`DeclaredTypeError` with its row and column. Columns that are not declared are still text.

Two things follow:

- Google Sheets gives numbers as they are displayed, so a cell shown as `1,234` or `£5` in an
  `int` or `float` column is now an error.
- Writing a typed column with blanks back to a sheet would have failed. `write_gsheet` now
  allows for it.

Top-level `dtypes` in an interface are applied later, by CIP-0024, and do not treat a blank
cell in a sheet as missing.

### 2026-12-28 (CI)

PR 186 passes CI and is merged.

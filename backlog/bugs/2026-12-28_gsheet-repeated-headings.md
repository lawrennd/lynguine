---
id: "2026-12-28_gsheet-repeated-headings"
title: "A Google Sheet with repeated headings cannot be read"
status: "Proposed"
priority: "Low"
created: "2026-12-28"
last_updated: "2026-12-28"
category: "bugs"
related_cips: []
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- gsheets
---

# Bug: A Google Sheet with repeated headings cannot be read

## Description

`to_store_dtypes` raises `AttributeError: 'DataFrame' object has no attribute 'dtype'` when
two columns have the same name. A sheet can have repeated headings. For CSV files pandas
renames the second one, such as `note.1`, so they are not affected.

## Acceptance Criteria

- [ ] A sheet with repeated headings is read, or the error names the repeated heading
- [ ] A test covers it

## Progress Updates

### 2026-12-28

Found while fixing `2026-12-27_gsheet-ignores-dtypes`, and reproduced on `to_store_dtypes`.
Not fixed.

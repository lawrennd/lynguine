---
id: "2027-01-01_cip0042-assess-types"
title: "CIP-0042: Clear the type errors in assess/"
status: "Completed"
priority: "Medium"
created: "2027-01-01"
last_updated: "2027-01-01"
category: "infrastructure"
related_cips: ["0042", "0040"]
github_prs: [206]
owner: "Neil D. Lawrence"
dependencies:
- "2027-01-01_cip0042-config-types"
tags:
- backlog
- cip0042
- typing
---

# Task: CIP-0042 — types in `assess/`

> **Note**: Backlog tasks are DOING the work defined in CIPs (HOW).

## Description

Five files in `assess/` are exempt from ty, with 191 findings between them. Most are in
`base.py` (126) and `views.py` (46). Clear them and remove the exemptions.

## Acceptance Criteria

- [x] No file in `assess/` is exempt from ty
- [x] The findings are cleared without changing behaviour. Errors may have clearer messages
- [x] The only `ty: ignore` comments are for `2026-12-27_unfinished-filter-and-compute-views`
- [x] The lynguine suite passes, and the referia suite passes against this branch

## Implementation Notes

- `DataObject` uses `types`, `_d` and some methods that only `CustomDataFrame` defines.
  Declare them on `DataObject`.
- `ViewsMixin` is only ever part of `CustomDataFrame`, so its methods annotate `self` as
  `CustomDataFrame`.
- `_d` holds a DataFrame for most stores and a Series for singleton ones. Which one depends
  on `_is_singleton_store`, which ty cannot follow, so the values are declared as `Any`.

## Related

- CIP: 0042 (step 6)
- Bugs found: `2027-01-01_loc-cannot-set-whole-row`, `2027-01-01_tally-repeated-entries`

## Progress Updates

### 2027-01-01

lynguine: 2,742 passed, 2 skipped. referia against this branch: 3,324 passed, 1 skipped,
no failures.

### 2027-01-01 (CI)

PR 206 passes CI and is merged.

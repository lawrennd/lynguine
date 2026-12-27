---
id: "2026-12-27_multiply-by-a-number-fails"
title: "Multiplying a CustomDataFrame by a number fails"
status: "Completed"
priority: "Medium"
created: "2026-12-27"
last_updated: "2026-12-28"
category: "bugs"
related_cips: ["0042"]
github_prs: [181]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- assess
---

# Bug: multiplying a `CustomDataFrame` by a number fails

## Description

`frame * 2` and `frame.multiply(2)` raise `AttributeError`. `multiply` works out the right
answer in `data`, then ignores it and calls `other.to_pandas()`. Ruff reports `data` as
unused (`F841`).

## Acceptance Criteria

- [x] `frame * 2` and `frame.multiply(2)` match pandas
- [x] Multiplying two frames gives the same result as before
- [x] A test fails before the fix

## Related

- CIP: 0042
- Backlog: `2026-12-27_unfinished-filter-and-compute-views`, where this was first recorded

## Progress Updates

### 2026-12-27

`multiply` now returns `data`. The new test failed before the change and passes after it.

### 2026-12-28 (CI)

PR 181 passes CI and is merged.

---
id: "2027-01-01_cip0042-config-types"
title: "CIP-0042: Clear the type errors in config/"
status: "Completed"
priority: "Medium"
created: "2027-01-01"
last_updated: "2027-01-01"
category: "infrastructure"
related_cips: ["0042"]
github_prs: [205]
owner: "Neil D. Lawrence"
dependencies:
- "2026-12-28_cip0042-access-util-types"
tags:
- backlog
- cip0042
- typing
---

# Task: CIP-0042 — types in `config/`

> **Note**: Backlog tasks are DOING the work defined in CIPs (HOW).

## Description

`config/context.py` and `config/interface.py` are exempt from ty, with 64 findings between
them (13 and 51). Clear them and remove the exemptions. `assess/` is separate work.

## Acceptance Criteria

- [x] No file in `config/` is exempt from ty
- [x] The findings are cleared without `ty: ignore`
- [x] `Interface(data=None, ...)` works, as its docstring says
- [x] The lynguine suite passes, and the referia suite passes against this branch

## Implementation Notes

- Most findings are `_data` and `_parent`, which the base classes use but do not declare.
- `Interface.__init__` is documented to accept `data=None`, but it looked in `data` before
  replacing `None`, so it raised `TypeError` when given a directory or file name.

## Related

- CIP: 0042 (step 6, `config/` only)

## Progress Updates

### 2027-01-01

lynguine: 2,730 passed, 2 skipped. referia against this branch: 3,234 passed, 1 skipped,
no failures.

### 2027-01-01 (CI)

PR 205 passes CI and is merged.

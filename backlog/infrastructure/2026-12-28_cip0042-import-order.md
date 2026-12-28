---
id: "2026-12-28_cip0042-import-order"
title: "CIP-0042: Sort imports and turn on I"
status: "Completed"
priority: "Medium"
created: "2026-12-28"
last_updated: "2026-12-28"
category: "infrastructure"
related_cips: ["0042"]
github_prs: [190]
owner: "Neil D. Lawrence"
dependencies:
- "2026-12-28_cip0042-pyupgrade"
tags:
- backlog
- cip0042
- lint
---

# Task: CIP-0042 — import order

> **Note**: Backlog tasks are DOING the work defined in CIPs (HOW).

## Description

Sort the imports with Ruff's `I` rule and turn it on, without breaking code that relies on
the order in which modules load.

## Acceptance Criteria

- [x] Imports whose order matters are found and checked
- [x] No import is added, removed or renamed
- [x] Every module that loaded on its own before still does, with the same contents
- [x] `I` is on for `lynguine/`, with any exceptions explained
- [x] The lynguine suite passes, and the referia suite passes against this branch

## Implementation Notes

- `security/__init__.py` is exempt. Its imports are grouped under headings, which sorting
  would separate from their names.
- `access/_yaml_markdown.py` uses `yaml` from `access/io.py` while that module is still
  loading, so `io.py` must import `yaml` before it. Sorting keeps that order.
- Four modules could not be loaded on their own before this change, and still cannot:
  - `access/_directory.py` and `access/_yaml_markdown.py` are parts of `access/io.py`, and
    load through it.
  - `convert.py` needs the `stringcase` package, which was not installed.
  - `ndlconvert.py` imports `lynguine.data`, which does not exist.

## Related

- CIP: 0042 (step 5)

## Progress Updates

### 2026-12-28

lynguine: 2,159 passed, 2 skipped. referia against this branch: 2,335 passed, no failures.

### 2026-12-28 (CI)

PR 190 passes CI and is merged.

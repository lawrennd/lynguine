---
id: "2026-12-27_cip0042-pyflakes-gate"
title: "CIP-0042: Clear the remaining Pyflakes findings and turn on all F rules"
status: "Completed"
priority: "Medium"
created: "2026-12-27"
last_updated: "2026-12-28"
category: "infrastructure"
related_cips: ["0042"]
github_prs: [181]
owner: "Neil D. Lawrence"
dependencies:
- "2026-12-27_cip0042-unused-imports"
tags:
- backlog
- cip0042
- lint
- ruff
---

# Task: CIP-0042 — all Pyflakes rules in CI

> **Note**: Backlog tasks are DOING the work defined in CIPs (HOW).

## Description

After the package's unused imports were cleared, 246 findings remained: 99 `F811`, 61
`F401`, 54 `F541` and 32 `F841`. Clear them, then select `F` in the Ruff configuration.

## Acceptance Criteria

- [x] `ruff check lynguine` passes with `E9`, `E722` and `F`, on the package and its tests
- [x] Each unused variable is read before it is removed
- [x] Calls that also reject bad input are kept
- [x] A new unused import makes the check fail
- [x] The lynguine suite passes, and the referia suite passes against this branch

## Implementation Notes

- Most `F811` reports came from importing `mocker` from `pytest_mock`. pytest provides it
  as a fixture, so the import is not needed.
- `read_gsheet` and the server's `handle_compute` still make a call whose result is not
  used, because it rejects bad input.
- `fake.row_allocation_additional_scores_series` is removed. It built its data and then
  returned nothing, and nothing called it.

## Related

- CIP: 0042 (step 1)
- Backlog: `2026-10-11_introduce-ruff-minimal-lint`
- Bugs found: `2026-12-27_multiply-by-a-number-fails` (fixed),
  `2026-12-27_tally-which-options-fail`, `2026-12-27_convert-year-iso-full-dates`,
  `2026-12-27_gsheet-ignores-dtypes`

## Progress Updates

### 2026-12-27

All findings cleared and `F` selected. lynguine: 2,065 passed, 2 skipped. referia against
this branch: 2,335 passed, no failures.

### 2026-12-28 (CI)

PR 181 passes CI and is merged.

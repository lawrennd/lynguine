---
id: "2026-12-28_cip0042-mutable-defaults"
title: "CIP-0042: Check mutable defaults and turn on B006"
status: "Completed"
priority: "Medium"
created: "2026-12-28"
last_updated: "2026-12-28"
category: "infrastructure"
related_cips: ["0042"]
github_prs: [187]
owner: "Neil D. Lawrence"
dependencies:
- "2026-12-28_cip0042-access-util-types"
tags:
- backlog
- cip0042
- lint
---

# Task: CIP-0042 — mutable defaults

> **Note**: Backlog tasks are DOING the work defined in CIPs (HOW).

## Description

A list or dictionary used as a default argument is shared between calls, so a change made in
one call is seen by the next. Ruff's `B006` rule found 40. Check whether each is ever
changed, fix those that are, and turn the rule on.

## Acceptance Criteria

- [x] Each of the 40 is checked for changes, including where it is passed on
- [x] Defaults that are changed are fixed, with tests
- [x] `B006` is on for all of `lynguine/`
- [x] The lynguine suite passes, and the referia suite passes against this branch

## Implementation Notes

- One default was changed: `local` in `view_to_value`. See
  `2026-12-28_view-local-values-leak`.
- The others are only read. Most are now declared `Mapping` or `Sequence`, which the rule
  accepts because these types have no methods that change them. The default values are the
  same, and passing `None` is handled as before.

## Related

- CIP: 0042 (step 5)
- Bug found, not fixed: `2026-12-28_colspecs-changed-by-constructor`

## Progress Updates

### 2026-12-28

lynguine: 2,140 passed, 2 skipped. referia against this branch: 2,335 passed, no failures.

### 2026-12-28 (CI)

PR 187 passes CI and is merged.

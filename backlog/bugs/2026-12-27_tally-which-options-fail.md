---
id: "2026-12-27_tally-which-options-fail"
title: "Four of the tally "which" options always fail"
status: "Completed"
priority: "High"
created: "2026-12-27"
last_updated: "2026-12-28"
category: "bugs"
related_cips: ["0042"]
github_prs: [182]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- assess
- views
---

# Bug: four of the tally `which` options always fail

## Description

`tally_series` in `assess/views.py` raises `AttributeError` when `which` is `pop`, `bottom`,
`previous` or `next`. The helper `subind_val` reads `subindices.dtypegg`, a typo for
`dtype`. It has been there since at least 2024-07-06.

`earlier`, `later`, `others` and `all` do not use that helper, and work.

## Acceptance Criteria

- [x] All eight options return the expected subindices
- [x] Each has a test, including the first and last positions, where `previous` and `next`
      run off the end

## Implementation Notes

Correcting the typo lets the code run for the first time, so check what it returns.
`next` at the first position asks for item `-1`, which is the last one, and does not raise
the `IndexError` that the code expects. Both helpers also accept `reverse` and ignore it.

## Related

- CIP: 0042

## Progress Updates

### 2026-12-27

Found while clearing `F841`, and reproduced for all four options. Not fixed.

Fixed later the same day. Tests for all eight options were written first. With only the typo
corrected, `next` at the first entry returned the last one, as suspected. It now stays on
the current entry, as `previous` does at the last.

An existing test had hidden the typo by ignoring `AttributeError`. It no longer does.

Two points are left as they were:

- `reverse` is accepted and has no effect.
- The option names assume the latest entry comes first. `set_subindex` assumes the latest
  is last, and referia sorts ascending unless told otherwise. For a series in that order,
  `previous` gives the entry after the current one in time.

### 2026-12-28 (CI)

PR 182 passes CI and is merged.

---
id: "2026-12-26_cip0040-explicit-compute-index"
title: "Plan and apply computes for a named index"
category: "features"
status: "In Progress"
priority: "High"
created: "2026-12-26"
last_updated: "2026-12-28"
owner: "Neil Lawrence"
github_issue: ""
dependencies:
  - "2026-12-26_cip0040-explicit-cell-access"
related_cips:
  - "0040"
---

# Task: Plan and apply computes for a named index

## Description

Let `Compute.plan` and `Compute.run` take an index and sub-entry, and make
`Compute.apply` write to the plan's index without moving the focus (CIP-0040, step 4).
Do not merge this before referia's overrides accept the new arguments (step 2).

## Acceptance Criteria

- [x] `plan(index=None)` behaves as it does now
- [x] `apply` leaves the focus unchanged
- [x] Two interleaved plans for different rows, or entries of one row, write to their own
- [x] Computes on series columns still run when no subindex is given
- [x] Compute views accept an index (they do not give a value yet, with or without one: see `2026-12-27_unfinished-filter-and-compute-views`)
- [x] referia overrides `_default_subindex` to give the first entry, before this is merged
- [x] The input memo key includes the subindex
- [x] A compute can still write to a series entry that does not exist yet, as `set_value` allows and `set_cell` does not
- [x] A subclass that counts `set_index` calls sees none
- [x] `run_all` timing is measured before and after

## Implementation Notes

`apply` currently leaves the focus on the plan's index. Search referia for
callers that rely on it. Issue #145 has a `run_all` benchmark to compare with.

## Related

- CIP: 0040
- lynguine CIP-0034
- referia CIP-0037

## Progress Updates

### 2026-12-26

Task created with Proposed status.

### 2026-12-28

Updated to match the corrections to CIP-0040.

Built on the branch `cip0040-compute-index`.

- With no index, `run` was compared before and after from many focus states, in lynguine
  and referia. The values written are the same. The focus differs only after some
  computes that raise: `apply` no longer leaves the column moved.
- `run_all` can now give different values on series columns. It used to carry the
  subindex in focus from one record to the next, which could add entries that belonged to
  another record. It now uses each record's default entry.
- `run_all` timing, one compute: 1000 records with no series, 0.63s before and 0.37s
  after. 300 records with a series, 0.23s before and 0.31s after, because each record's
  own entry is now looked up.
- referia's `run_populate_batch` is the only caller that applies a plan after the focus
  has moved. It does not need the focus to follow. `apply` no longer runs referia's
  `set_index` hooks there, so a post-compute no longer runs after a pooled result is
  written.

Left for referia, when it takes this version of lynguine:

- The stand-in frame in `tests/test_populate_batch.py` needs `_require_column`,
  `_read_cell` and `_put_cell`.
- `test_run_all` in `referia/tests/test_assess_compute.py` needs to expect the index.
- The exception for `plan` and `run` in its signature test can go.

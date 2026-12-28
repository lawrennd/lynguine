---
id: "2026-12-26_cip0040-explicit-compute-index"
title: "Plan and apply computes for a named index"
category: "features"
status: "Proposed"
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

- [ ] `plan(index=None)` behaves as it does now
- [ ] `apply` leaves the focus unchanged
- [ ] Two interleaved plans for different rows, or entries of one row, write to their own
- [ ] Computes on series columns still run when no subindex is given
- [ ] Compute views accept an index
- [ ] referia overrides `_default_subindex` to give the first entry, before this is merged
- [ ] The input memo key includes the subindex
- [ ] A compute can still write to a series entry that does not exist yet, as `set_value` allows and `set_cell` does not
- [ ] A subclass that counts `set_index` calls sees none
- [ ] `run_all` timing is measured before and after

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

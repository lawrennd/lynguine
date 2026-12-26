---
id: "2026-12-26_cip0040-explicit-compute-index"
title: "Plan and apply computes for a named index"
category: "features"
status: "Proposed"
priority: "High"
created: "2026-12-26"
last_updated: "2026-12-26"
owner: "Neil Lawrence"
github_issue: ""
dependencies:
  - "2026-12-26_cip0040-explicit-cell-access"
related_cips:
  - "0040"
---

# Task: Plan and apply computes for a named index

## Description

Let `Compute.plan` take an index, and make `Compute.apply` write to the plan's
index without moving the focus (CIP-0040, step 3).

## Acceptance Criteria

- [ ] `plan(index=None)` behaves as it does now
- [ ] `apply` leaves the focus unchanged
- [ ] Two interleaved plans for different rows write to their own rows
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

---
id: "2026-12-26_cip0040-explicit-cell-access"
title: "Read and write cells by index without moving the focus"
category: "features"
status: "Proposed"
priority: "High"
created: "2026-12-26"
last_updated: "2026-12-26"
owner: "Neil Lawrence"
github_issue: ""
dependencies: []
related_cips:
  - "0040"
---

# Task: Read and write cells by index without moving the focus

## Description

Add `get_cell` and `set_cell` to `CustomDataFrame`, build `get_value` and
`set_value` on them, and let the view methods take an index (CIP-0040, steps 1
and 2).

## Acceptance Criteria

- [ ] Explicit calls leave index, column, selector and subindex unchanged
- [ ] Focus and explicit forms agree for every store type
- [ ] A series store without a subindex raises
- [ ] `mapping`, `view_to_value` and `viewer_to_value` accept `index`, with no stale cache results

## Implementation Notes

referia's `CustomDataFrame.set_cell` has the same first three arguments and can
be removed once this lands.

## Related

- CIP: 0040
- referia CIP-0035

## Progress Updates

### 2026-12-26

Task created with Proposed status.

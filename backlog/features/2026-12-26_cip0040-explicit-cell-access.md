---
id: "2026-12-26_cip0040-explicit-cell-access"
title: "Read and write cells by index without moving the focus"
category: "features"
status: "Completed"
priority: "High"
created: "2026-12-26"
last_updated: "2026-12-28"
owner: "Neil Lawrence"
github_issue: ""
dependencies: []
related_cips:
  - "0040"
---

# Task: Read and write cells by index without moving the focus

## Description

Add `get_cell` and `set_cell` to `CustomDataFrame`. Build them, `get_value` and
`set_value` on shared private methods. Let the view methods, and the methods they
call, take an index and sub-entry (CIP-0040, steps 1 and 3).

## Acceptance Criteria

- [x] Explicit calls leave index, column, selector and subindex unchanged
- [x] Focus and explicit forms agree for every store type
- [x] `get_cell` and `set_cell` on a series column raise without a subindex
- [x] `get_value` and `set_value` keep their defaults, and do not call `get_cell` or `set_cell`
- [x] referia's suite passes with its present overrides
- [x] The view and subseries methods listed in the CIP accept `index`, `selector` and `subindex`, with no stale cache results

## Implementation Notes

referia's `CustomDataFrame.set_cell` has the same first three arguments and can
be removed once this lands (step 2). Its `set_cell` calls `set_value`, so `set_value`
must not call `set_cell`.

## Related

- CIP: 0040
- referia CIP-0035

## Progress Updates

### 2026-12-26

Task created with Proposed status.

### 2026-12-28

Updated to match the corrections to CIP-0040.

CIP-0040 accepted. Step 1 is done: `get_cell`, `set_cell`, `_read_cell` and `_write_cell`.
Step 2 was done in referia. Step 3 is done: the view and subseries methods.

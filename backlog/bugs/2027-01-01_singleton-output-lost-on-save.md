---
id: "2027-01-01_singleton-output-lost-on-save"
title: "Sorting or filtering a frame loses its singleton output on save"
status: "Completed"
priority: "High"
created: "2027-01-01"
last_updated: "2027-01-01"
category: "bugs"
related_cips: ["0028", "0048"]
github_prs: [207]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- assess
- singleton
- data-loss
---

# Bug: sorting or filtering a frame loses its singleton output on save

## Description

An `output` with `select:` holds one row (CIP-0028). These methods replace it with a table that
has a row for each input, with no error:

- `sort_values(inplace=True)` and `sort_index(inplace=True)`
- `filter` and `update_from_pandas`

`save_flows` then writes that table over the file. With input rows `x` and `y`, a file that
held `only,3,t` holds `x,3,t` and `y,3,t`. The row `only` is gone, so the next load finds no
values for it.

`_distribute_data` is the shared cause. It treats a store as a singleton only if its name is in
`types["parameters"]`. `augment_with_df` also damages the output, in a separate way.

No use of these methods on a frame with a singleton output was found in referia's own code.

## Acceptance Criteria

- [x] After each of these methods, a singleton output is still a singleton with its row key
- [x] Saving and loading again gives the same values
- [x] If the rows differ, there is an error and the file is not changed
- [x] `augment_with_df` adds to a singleton output correctly, or raises an error

## Related

- CIP: 0048, which stops this happening in other methods. This fix need not wait for it.

## Progress Updates

### 2027-01-01

`_distribute_data` and `augment_with_df` now ask `_is_singleton_store`, so a singleton output
keeps its value and row key. If the rows differ, the frame is left as it was.

Filtering to no rows also cleared parameters, which share this code. They now keep their values.

lynguine: 2,754 passed, 2 skipped. referia against this branch: 3,324 passed, 1 skipped,
no failures.

### 2027-01-01 (CI)

PR 207 passes CI and is merged.

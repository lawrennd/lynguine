---
id: "2026-12-27_unfinished-filter-and-compute-views"
title: "Compute.filter, compute views and scalar multiply do not work"
status: "Proposed"
priority: "Low"
created: "2026-12-27"
last_updated: "2026-12-27"
category: "bugs"
related_cips: ["0042"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- assess
- compute
- typing
---

# Bug: `Compute.filter`, compute views and scalar multiply do not work

## Description

ty reports the first two. Correcting the reported call is not enough in either case,
because the code behind it is unfinished.

**`Compute.filter`** (`assess/compute.py`)

- It calls `self.prep(filter)` without `data`, which raises `TypeError`.
- It then calls `data.filter_row`, which does not exist. The method is `filter_rows`.
- `CustomDataFrame` does not implement `filter_rows`, so the base class raises
  `NotImplementedError`. referia defines its own.

The existing tests mock `prep` and `filter_row`, so they pass.

**Compute views** (`assess/data.py`, `assess/views.py`)

- `summary_view_to_value` passes three arguments to `compute_to_value`, which takes one.
- `compute_to_value` returns the result of `Compute.run`, which is always `None`. A view
  such as `{"compute": {"function": "today"}}` also has no phase key, so nothing runs.

**Multiplying by a number** (`assess/base.py`)

- `frame * 2` raises `AttributeError`. `multiply` works out the right answer in `data`,
  then ignores it and calls `other.to_pandas()`.

## Acceptance Criteria

- [ ] Decide whether `Compute.filter` and compute views are wanted. Remove them, or
      make them work
- [ ] What remains is tested on a real `CustomDataFrame`, without mocking the method
      under test
- [ ] `frame * 2` matches pandas
- [ ] The matching `ty: ignore` comments are gone

## Implementation Notes

referia's `Compute.preprocess` also calls `data.filter_row`. See referia
`2026-12-27_legacy-calls-with-wrong-arguments`.

## Related

- CIP: 0042
- Backlog: `2026-12-27_cip0042-ty-gate`

## Progress Updates

### 2026-12-27

Task created. All the failures were reproduced on a real `CustomDataFrame`.

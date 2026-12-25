---
id: "2026-12-23_whole-column-compute"
title: "Run a compute function once over whole columns"
status: "Proposed"
priority: "Medium"
created: "2026-12-23"
last_updated: "2026-12-25"
category: "features"
related_cips: ["0034"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- feature
- compute
- performance
---

# Task: Run a compute function once over whole columns

## Description

Compute entries run once per row. For numeric work on large tables this is
slow. A single `add` over two columns took:

| Rows | Time |
|------|------|
| 300 | 0.83 s |
| 1,000 | 3.36 s |
| 3,000 | 9.52 s |

That is about 3 ms per row and grows linearly. The pods airline dataset uses
800,000 rows, which would take about 40 minutes for one operation.

Many vongole functions, including `add`, `subtract` and `multiply`, already
accept arrays. The cost is in the row-by-row loop around them.

## Acceptance Criteria

- [ ] A compute entry can declare that it runs once and writes a whole column
- [ ] Results match the row-by-row path for functions that support both
- [ ] A result of the wrong length raises an error naming the function and field
- [ ] Skipping of values already present has defined behaviour in this mode
- [ ] A benchmark for 100,000 rows is recorded

## Implementation Notes

This probably needs its own CIP, because it affects the plan, call and apply
phases introduced by CIP-0034 and how vongole declares what a function
supports. Timings are from a two-core Linux machine on Python 3.12, using
`run_all` with the `restricted` profile.

## Related

- ods [CIP-0009](https://github.com/lawrennd/ods/blob/main/cip/cip0009.md): pods 1.0.0
- CIP-0034: plan, call and apply phases
- CIP-0021: registry composition

## Progress Updates

### 2026-12-23

Task created (Proposed) as a prerequisite for ods CIP-0009.

### 2026-12-25

Second case: issue #145 reports about 8 ms per row for a pure string-tidying
candidate over 385,715 rows (mlresearch/authorsite). Part of the per-row
cost was the registry being rebuilt twice per row and entry, fixed in PR #146
(`2026-12-25_run-all-rebuilds-registry-per-row`), so the 3 ms per row above
should be re-timed. The fix does not remove the frame reads and writes per
row; this task is still the route to removing those. A CIP for this should
cover candidates declared `effect="pure"` as well as array functions.

---
id: "2026-12-25_run-all-rebuilds-registry-per-row"
title: "run_all rebuilds the compute registry twice per row"
status: "Completed"
priority: "High"
created: "2026-12-25"
last_updated: "2026-12-25"
category: "bugs"
related_cips: ["0034", "0021", "0025"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- compute
- performance
---

# Task: run_all rebuilds the compute registry twice per row

## Description

Issue #145 reports that `Compute.run_all` costs about 8 ms per row on a
trivial pure candidate (stage `03_normalise` of mlresearch/authorsite: 385,715
rows, about 32 minutes).

Profiling a synthetic stage of the same shape (one compute, four `row_args`,
a trivial function) showed that `prep` called `_compute_functions_list()`
twice for each entry on each row, once from `gcf_` and once from `gca_`. Each
call rebuilds the access entries and, when the vongole registry is composed,
the admitted entries and the candidate entries, with a shadow check and a
fresh wrapper for every candidate. vongole's `Compute` subclass composes
admitted and candidate entries again on top of lynguine's list.

`run_all` already goes through the CIP-0034 plan, call and apply phases, and
referia's `run_populate_batch` (CIP-002B) only pools `call`, so pointing
`run_all` at the batch runner would not have helped.

## Acceptance Criteria

- [x] `run` and `run_all` build the registry once, not once per row and entry
- [x] Subclass overrides of `_compute_functions_list` still apply
- [x] Nested `run` inside `run_all` reuses the outer snapshot
- [x] The snapshot is cleared on exit, including after an exception
- [x] Lookups outside a run still rebuild, so newly registered functions are seen
- [x] Full test suite passes

## Implementation Notes

`Compute.function_list_scope()` is a context manager that calls
`_compute_functions_list()` once and stores the result; `gcf_` and `gca_`
read it through `_function_list()`. `run` and `run_all` open the scope.
Functions registered while a scope is open are not seen until it closes.

Measured CPU time per row on the synthetic stage with the real access list,
interleaving old and new code: about 1.4–1.9 ms before, 0.7–0.85 ms after.
The authorsite stage, which runs a candidate under the development profile,
should gain more; that is not yet measured.

## Related

- Issue: #145
- PR: #146
- CIP-0034: plan, call and apply phases
- CIP-0021 / CIP-0025: registry composition and development candidates
- Follow-ups: `2026-12-25_measure-run-all-on-authorsite`,
  `2026-12-25_customdataframe-columns-rebuilds-index`,
  `2026-12-23_whole-column-compute`

## Progress Updates

### 2026-12-25

Profiled, fixed and tested; PR #146 opened. Completed.

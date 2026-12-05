---
id: "2026-12-05_cip0011-engine-phase-orchestration"
title: "CIP-0011: Implement phase pipeline + access thin finalize policy"
status: "Completed"
priority: "High"
created: "2026-12-05"
last_updated: "2026-12-05"
category: "infrastructure"
related_cips: ["0011"]
owner: "lawrennd"
dependencies:
- "2026-12-05_cip0011-contract-tests"
tags:
- backlog
- infrastructure
- cip0011
- compute
- phases
---

# Task: Engine phase orchestration + access policy

> CIP-0011 step 3 — decisions 1B (+ wrappers), 2A, and 5.

## Description

Make `lynguine.assess.compute.Compute` honour the three-phase contract:

1. Keep `run(data, interface)` as a **single-phase** runner.
2. Add a pipeline method (working name `run_pipeline`) that runs stored `_computes` in order: `precompute` → `compute` → `postcompute`.
3. Thin wrappers: `run_all(..., pre=, post=)` and/or `compute_pre` / `compute_post` that call the pipeline for old referia shapes.
4. Fix `preprocess` to use the `precompute` list (not `interface["compute"]`).
5. Fix docstrings that claim three-phase `run` today.
6. Access `finalize_data`: stay thin; **clear error** if nested load compute asks for `postcompute` / `column_args` / `subseries_args`.
7. Mark dead then delete legacy `lynguine/compute.py` after merging any unique behaviour into `assess.compute`.

Default aggregate writeback remains **focused row** (`set_value_column` style).

## Acceptance Criteria

- [x] Pipeline runs stored phases in order; contract tests green
- [x] `run` remains single-phase; docstring matches behaviour
- [x] `preprocess` / `run_all` align with Accepted API
- [x] Access finalize rejects assess-only features with actionable errors
- [x] Legacy `lynguine/compute.py` removed or emptied with import redirects if needed
- [x] No silent no-op for top-level `postcompute` on assess paths

## Implementation Notes

- `run_pipeline`, `run_all(pre=, post=)`, `compute_pre` / `compute_post`
- Fixed `column_args` (`otherdf` bug) + added `CustomDataFrame.get_column_values`
- Deleted orphan `lynguine/compute.py`

## Related

- CIP: 0011
- Depends on: `2026-12-05_cip0011-contract-tests`
- Unblocks: referia hook translation; docs; CIP-0010 honesty notes

## Progress Updates

### 2026-12-05

Task created on CIP-0011 backlog breakdown.

### 2026-12-05 (later)

Engine + access policy landed on `cip0011-compute-phase-wiring`.

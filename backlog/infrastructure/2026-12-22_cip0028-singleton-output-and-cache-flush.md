---
id: "2026-12-22_cip0028-singleton-output-and-cache-flush"
title: "CIP-0028 Phases 2–3: singleton output reduction (select) and save_cache_flows"
status: "Completed"
priority: "High"
created: "2026-12-22"
last_updated: "2026-12-22"
category: "infrastructure"
related_cips: ["0028"]
owner: "Neil D. Lawrence"
dependencies:
- "2026-12-22_cip0028-inherit-along-morphisms"
tags:
- backlog
- infrastructure
- cip0028
- assess
- reduce
- cache
---

# Task: CIP-0028 Phases 2–3 — singleton `output` reduction (`select`) and `save_cache_flows`

## Description

Support singleton `output` (and `cache`) stores declared with explicit `index` and `select` in `CustomDataFrame` so tall-input stages can aggregate full columns via `column_args` into a one-row output store (`codebook.parquet`), and expose `CustomDataFrame.save_cache_flows()` for cache-only batch checkpoints.

## Acceptance Criteria

- [x] `output` (or `cache`) declaring `select: <row_key>` requires an explicit `index:` (`REQ-000C`), raising `ValueError` if `index` is absent.
- [x] `from_flow` initialises missing singleton stores (and missing `types["parameters"]` stores) as a `pd.Series` indexed by `columns` with `name=select` rather than allocating a DataFrame over `cdf.index`.
- [x] Existing singleton `output` files load the selected row as a `pd.Series`, support scalar `get_value` / `set_value` independent of `self._index` on a tall `input` frame, and round-trip cleanly through `save_flows()` via `_parameter_series_for_write` (parquet and YAML).
- [x] `CustomDataFrame.save_cache_flows()` persists only `types["cache"]` partitions and leaves `output`, `parameters`, `also_materialize`, and `pack` untouched.
- [x] End-to-end flow tests and documentation cover `inherit.along`, singleton `output`, and `save_cache_flows()`.

## Implementation Notes

- Add `_is_singleton_store(typ)` on `CustomDataFrame` and route scalar lookup, mutation, row-addition rejection, and write serialisation consistently alongside `types["parameters"]`.

## Related

- CIP: `0028`
- PRs: []
- Documentation: `cip/cip0028.md`

## Progress Updates

### 2026-12-22

Task created upon acceptance of CIP-0028; status set to Ready.
Implemented in `lynguine/assess/data.py` with flow tests in `lynguine/tests/test_singleton_output_reduce.py` and documentation in `docs/getting_started/stacking.rst` and `docs/compute_framework.md`; status set to Completed.

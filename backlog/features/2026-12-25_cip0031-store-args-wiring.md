---
id: "2026-12-25_cip0031-store-args-wiring"
title: "store_args: accept in gca_, resolve in resolve_kwargs, include in CIP-001F memo key"
status: "Completed"
priority: "High"
created: "2026-12-25"
last_updated: "2026-12-25"
category: "features"
related_cips: ["0031"]
owner: "Neil D. Lawrence"
dependencies: ["2026-12-25_cip0031-store-column-resolution"]
tags:
- backlog
- features
- compute
- memo
---

# Task: store_args — wiring into compute entries and memo

> **Note**: Implements CIP-0031 (`store_args`), compute-entry side.

## Description

- `Compute.gca_` accepts `store_args={}` and returns it in the compute
  dict alongside `column_args` and the other argument sources.
- `resolve_kwargs` (inside `Compute.gcf_`) and `compute_function` gain a
  `store_args` parameter. For each entry, call `self._store_column(spec)`.
- Precedence: apply `store_args` after `function_args` and before
  `column_args`, keeping the existing "warn on override" behaviour.
- CIP-001F memo: when `_memo_inputs_enabled` is true, the memo key includes
  each store's resolved path and `mtime` (not only the resolved list
  values).
- `store_args` never writes. Nothing is added to the focused frame or to
  `colspecs`.

## Acceptance Criteria

- [x] Entries without `store_args` behave exactly as before
- [x] Integration: `store_args` alongside `row_args` in a precompute run
      via `Compute.run`; a toy registered function echoes its kwargs
- [x] Override order tested: a name in both `function_args` and
      `store_args`, and in both `store_args` and `column_args`, logs the
      warning and the later source wins
- [x] Memo: unchanged store gives a skip; touching the store file forces a
      re-run
- [x] Restricted profile: `store_args` with a vongole-admitted function
      works under the default restricted profile
- [x] Focused frame and `colspecs` unchanged after a `store_args` compute

## Implementation Notes

`gca_` enumerates argument sources explicitly (around line 734 of
`lynguine/assess/compute.py`) and `resolve_kwargs` is at around line 819.
The memo helpers (`_memo_inputs_enabled`, `_jsonable_for_memo`) are near
line 410. See CIP-0031 *Resolution rules* 6–7 and *Where the code goes*.

## Related

- CIP: 0031
- CIP-001F: `skip_if_inputs_unchanged` memoisation

## Progress Updates

### 2026-12-25

Task created with Ready status.

Completed. `gca_` accepts and validates `store_args`; `resolve_kwargs` and
`compute_function` resolve it after `function_args` and before
`column_args`, warning on override. With memo on, `_input_memo_digest`
takes `(path, mtime_ns)` for every store and `align` store read
(`Compute._store_stamps`); entries without `store_args` keep their old
digests. Stores are read in `plan`, so `call` still never touches disk
and pooling is unaffected. Eight integration tests added to
`lynguine/tests/test_cip0031_store_args.py`; full lynguine suite passes
(1741). vongole's suite shows the same three pre-existing failures
(missing sklearn, MPPCA golden values) with and without this change.

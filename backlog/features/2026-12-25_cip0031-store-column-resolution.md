---
id: "2026-12-25_cip0031-store-column-resolution"
title: "store_args: resolve a declared store column (lookup, confinement, cache, align, default)"
status: "Completed"
priority: "High"
created: "2026-12-25"
last_updated: "2026-12-25"
category: "features"
related_cips: ["0031"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- features
- compute
- stores
---

# Task: store_args — resolve a declared store column

> **Note**: Implements CIP-0031 (`store_args`), store-reading side.

## Description

Add a private `Compute._store_column(spec)` that turns one `store_args`
spec (`{store, column, align?, default?}`) into a plain Python `list`.

- `Compute.__init__` keeps `self._interface = interface`. No store is read
  at construction.
- Add a helper (in `lynguine/assess/compute.py`, or
  `lynguine/access/stores.py` if it grows) that recognises store mappings:
  top-level interface keys with `type` and `filename`. Directory stores
  (`source`) are recognised and refused by name.
- Lookup: `store` must name a declared store. Unknown names, and `input`,
  `output` and `data`, raise `ValueError` listing the declared stores.
- Read through `lynguine.access.io.read_data` with `directory` resolved
  against the interface directory, so `confine_configured_path` (REQ-000A)
  and declared encodings (CIP-0015) apply.
- `column` may be a column name or the store's `index` name (gives index
  values). A missing column in an existing store raises `ValueError`.
- Missing store file: return `default` (default `[]`) and log at debug.
- `align: <store>`: the other store must share the index name. Reindex to
  its order; missing rows become `None`.
- Cache reads per `Compute` instance, keyed by resolved path and `mtime`.

## Acceptance Criteria

- [x] Tmp-dir interface with `input`, a `phrases` YAML store and a `grounds`
      parquet store
- [x] Column read returns a list in store order
- [x] Index name as `column` returns index values
- [x] `align` reorders and fills `None` for missing rows; mismatched index
      names raise
- [x] Missing file gives `default`; missing column raises `ValueError`
- [x] Unknown store and `store: input` raise `ValueError` listing declared
      stores
- [x] A store path outside the interface directory is refused (REQ-000A)
- [x] Cache: a second call does not re-read; touching the file does

## Implementation Notes

`_store_column` should also return (or expose) the resolved path and
`mtime` of each store it read, so the memo integration in
`2026-12-25_cip0031-store-args-wiring` can include them without re-stat'ing.
See CIP-0031 *Resolution rules* 1–5.

## Related

- CIP: 0031
- REQ-000A: Constrained filesystem access

## Progress Updates

### 2026-12-25

Task created with Ready status.

Completed.

Implemented `STORE_ARGS_RESERVED`, `_is_store_spec`,
`Compute._declared_store_names`, `_store_details`, `_read_store` and
`_store_column` in `lynguine/assess/compute.py`, with 23 tests in
`lynguine/tests/test_cip0031_store_args.py`. Full suite passes.

Deviation from the CIP text: lynguine has no `filenames`/`glob` store
keys, so only single-file stores (`type` + `filename`) are readable;
directory stores raise a named error. CIP-0031 updated to match.
`_read_store` returns the resolved path, for the memo key in
`2026-12-25_cip0031-store-args-wiring`.

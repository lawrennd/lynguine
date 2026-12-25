---
id: "2026-12-25_cip0031-store-column-resolution"
title: "store_args: resolve a declared store column (lookup, confinement, cache, align, default)"
status: "Ready"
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
  top-level interface keys with `type` and `filename` or
  `filenames`/`glob`. Keep it consistent with vongole's
  `named_store_status`.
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

- [ ] Tmp-dir interface with `input`, a `phrases` YAML store and a `grounds`
      parquet store
- [ ] Column read returns a list in store order
- [ ] Index name as `column` returns index values
- [ ] `align` reorders and fills `None` for missing rows; mismatched index
      names raise
- [ ] Missing file gives `default`; missing column raises `ValueError`
- [ ] Unknown store and `store: input` raise `ValueError` listing declared
      stores
- [ ] A store path outside the interface directory is refused (REQ-000A)
- [ ] Cache: a second call does not re-read; touching the file does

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

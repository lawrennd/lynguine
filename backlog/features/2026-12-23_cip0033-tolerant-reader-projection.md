---
id: "2026-12-23_cip0033-tolerant-reader-projection"
title: "Tolerant column projection in finalize_data, parquet and CSV readers"
status: "Completed"
priority: "High"
created: "2026-12-23"
last_updated: "2026-12-25"
category: "features"
related_cips: ["0033"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- features
- access
- performance
- parquet
- csv
---

# Task: Tolerant column projection in finalize_data, parquet and CSV readers

> **Note**: Implements CIP-0033 (Column projection through inherit), reader side.

## Description

Add `projection: partial` to the read specification vocabulary. Under it,
`select_columns` and `ignore_columns` name columns that may be absent from
a given source; absent names are dropped silently instead of raising.
Default (no `projection` key) behaviour is unchanged.

- `finalize_data`: honour `projection: partial` for `select_columns` and
  `ignore_columns`.
- `_parquet_projection`: same tolerance; for `ignore_columns`, build the
  column list from `schema_arrow` names minus exclusions, plus index
  metadata columns and keys.
- `read_csv`: pass `usecols` (a list for select, a callable for ignore)
  derived from the projection, plus keys.
- `parquet_directory` (CIP-0037): a pushed-down projection on a leaf of
  this type narrows each source entry's `columns` at read time
  (intersect with an entry's own `columns`; keep `store_fields` path
  columns, since `sourceDirectory` is typically the index). Absent
  names are tolerated as for `type: parquet`.

## Acceptance Criteria

- [x] Specs without `projection: partial` behave exactly as before
- [x] Parquet: only projected columns passed to `pq.read_table`, for both
      select and exclude forms
- [x] CSV: only projected columns passed to `read_csv`
- [x] `parquet_directory`: only projected columns passed to
      `pq.read_table`; path fields always kept
- [x] Other formats narrow in `finalize_data` after the read
- [x] Projected frame equals the full frame restricted to the requested
      names (or minus the excluded ones)
- [x] Tests cover absent names, keys retained, rename and ignore keys
      retained for validation

## Implementation Notes

Key retention (`index`, `on`, composed `index`) is the push-down's job,
but the reader must never drop the declared index column. See CIP-0033
sections *Reader behaviour by format* and *Exclude form*.

## Related

- CIP: 0033
- CIP-001D: parquet projection (`_parquet_projection`)

## Progress Updates

### 2026-12-23

Task created with Ready status.

### 2026-12-25

Re-checked against `main` after CIP-0037. Added `parquet_directory`
scope. Note: `_CSV_KEY_HINTS` warns on a user-written `usecols` and points
to `select_columns`; the reader passes `usecols` to pandas internally, so
that hint stays as it is.

Implemented. `projection: partial` is read by `_partial_projection` in
`lynguine/access/io.py`; an unknown value or a non-list name list raises
`ValueError`. The declared index (including `row_number`) and directory
`store_fields` are always kept; rename keys are read so they stay strictly
validated. CSV uses a callable `usecols` for both forms (so `dtypes` for
unread columns are harmless). Parquet keeps pandas index metadata columns;
a projection that drops nothing reads with no `columns` argument.
`parquet_directory` narrows each entry after intersecting with its own
`columns`, whose names stay strict. Partial select returns columns in
select order, matching strict select. Tests:
`lynguine/tests/test_cip0033_partial_projection.py` (41; 15 skip without
pyarrow). Full suite 1831 passed.

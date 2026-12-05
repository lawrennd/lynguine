---
id: "2026-11-29_parquet-column-projection"
title: "Make select_columns limit parquet reads"
status: "Completed"
priority: "High"
created: "2026-11-29"
last_updated: "2026-11-29"
category: "features"
related_cips: ["001D"]
owner: "Neil D. Lawrence"
dependencies: ["2026-11-29_store-load-benchmark"]
tags:
- backlog
- features
- performance
- yaml
- parquet
---

# Task: Make select_columns limit parquet reads

> **Note**: Implements CIP-001D (Faster store loading: C YAML loader and parquet column projection).

## Description

Have `read_parquet` pass `select_columns` to `pq.read_table(columns=...)`, always including the declared index column, and run `_python_lists_from_parquet` only on columns that were read. Keep the post-load `select_columns` step as a final check with a clear missing-column error.

## Acceptance Criteria

- [x] Subset read equals full read followed by selection
- [x] Index column always present
- [x] Missing column error names the column and the available columns
- [x] Callers relying on `add_columns` with `select_columns` checked (CIP-001D open question)
- [x] Benchmark shows the speed-up on the wide-column fixture
- [x] `poetry run pytest` passes

## Implementation Notes

The index is a parquet column or the pandas index depending on how the file was written; handle both.

## Related

- CIP: 001D

## Progress Updates

### 2026-11-29
Task created from accepted CIP-001D.

### 2026-11-29 — Implemented

- `read_parquet` calls `_parquet_projection`, which reads the file footer
  only, and passes `columns=` to `pq.read_table`. It reads:
  `select_columns`, plus `rename_columns` keys and `ignore_columns` (so their
  "missing column" ValueErrors still fire), plus pandas index columns from the
  file metadata (so the index is restored identically). Names not in the file
  (for example `add_columns`) are left out and `finalize_data` handles them as
  before.
- Falls back to a full read when `select_columns` is absent, empty,
  non-string, selects every column, or projects to nothing.
- Tests (`test_parquet_column_projection.py`, 14): result equals full read
  then `.loc`; order respected; rename-then-select; missing rename/ignore key
  still ValueError; missing selected column still KeyError; `add_columns`;
  fallbacks; pandas named index restored. Full suite: 1339 passed.
- Benchmark (169 MB pack): subset read 11.3 s -> 0.01 s (all columns
  0.60 s). Matches pyarrow's subset read.
- Not done here: the `add_columns` interaction is covered, but callers that
  read the same file twice with different selects still pay per read.

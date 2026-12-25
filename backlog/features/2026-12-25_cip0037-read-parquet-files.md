---
id: "2026-12-25_cip0037-read-parquet-files"
title: "parquet_directory: columns option and read_parquet_files"
status: "Ready"
priority: "High"
created: "2026-12-25"
last_updated: "2026-12-25"
category: "features"
related_cips: ["0037"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- features
- access
- directory-reader
- parquet
---

# Task: parquet_directory — `columns` option and `read_parquet_files`

> **Note**: Implements CIP-0037, reader side.

## Description

- `read_directory` reads `columns` per source entry, falling back to the
  top-level details (the source entry wins), and threads it through the
  batch tuples as `payload_field` is in CIP-0036. `glob` defaults to
  `*.parquet` for this type.
- Add `read_parquet_files(filenames, columns, source_directory, ...)` beside
  `read_files`. For each file in sorted path order it calls
  `pd.read_parquet(path, columns=...)`, appends `sourceRoot`,
  `sourceDirectory` and `sourceFile` to every row, and concatenates the
  frames. It does not go through `pd.json_normalize`, so array cells stay
  arrays.
- A column missing from a file raises `ValueError('Parquet file "<path>"
  has no column "<name>"; its columns are …')`.
- A projected column with the same name as a source field raises the
  existing "already in the data" error.

## Acceptance Criteria

- [ ] One-row and multi-row files each give one row per file row, with the
      three source fields
- [ ] Array cells survive as `numpy` arrays
- [ ] Projection reads only the named columns, checked with a column that
      would fail to decode
- [ ] A missing column names the file, the column and the file's columns
- [ ] A column colliding with a source field raises
- [ ] Files are read in sorted path order
- [ ] A source entry's `columns` overrides the top-level `columns`
- [ ] Tests that need `pyarrow` skip without it, so the core CI job passes

## Implementation Notes

See CIP-0037 *Semantics* and *Implementation*. `read_directory` is around
line 1125 of `lynguine/access/io.py` and `read_files` around line 1337.
Keep the tests next to `test_directory_list_payload.py` in style.

## Related

- CIP: 0037
- CIP-0036: `payload_field` (same threading through batch tuples)
- CIP-0018: directory source roots and `exclude`

## Progress Updates

### 2026-12-25

Task created with Ready status.

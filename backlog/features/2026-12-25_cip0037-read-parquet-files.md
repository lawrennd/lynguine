---
id: "2026-12-25_cip0037-read-parquet-files"
title: "parquet_directory: columns option and read_parquet_files"
status: "Completed"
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
- Add `read_parquet_files(filelist, store_fields, source_directory, columns)` beside
  `read_files`. For each file in sorted path order it calls
  `pd.read_parquet(path, columns=...)`, appends `sourceRoot`,
  `sourceDirectory` and the filename field to every row, and concatenates the
  frames. It does not go through `pd.json_normalize`, so array cells stay
  arrays.
- A column missing from a file raises `ValueError('Parquet file "<path>"
  has no column "<name>"; its columns are …')`.
- A projected column with the same name as a source field raises the
  existing "already in the data" error.

## Acceptance Criteria

- [x] One-row and multi-row files each give one row per file row, with the
      three source fields
- [x] Array cells survive as `numpy` arrays
- [x] Projection reads only the named columns: a spy on `pq.read_table`
      shows only they are requested, and the others are absent from the frame
- [x] A missing column names the file, the column and the file's columns
- [x] A column colliding with a source field raises
- [x] Files are read in sorted path order
- [x] A source entry's `columns` overrides the top-level `columns`
- [x] Tests that need `pyarrow` skip without it, so the core CI job passes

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

Later (dispatch task): the top-level `columns` fallback was removed;
projection is per source entry only.


Task created with Ready status.

Completed. `read_directory` gains `columns` (source entry over details) in
its batch tuples and a `batch_reader` hook; `read_parquet_files` and
`read_parquet_directory` are in `lynguine/access/io.py`, with 21 tests in
`lynguine/tests/test_parquet_directory_reader.py` (19 skip without
`pyarrow`). Full suite passes (1778).

Decisions that differ from the CIP text, which is updated to match:

- The filename field is `sourceFilename`, not `sourceFile`. The other
  directory readers stamp `sourceFilename` (via `update_store_fields`);
  `sourceFile` is only the fallback when `store_fields` is `None`.
  `read_parquet_directory` follows the siblings and honours `store_fields`.
- The decode-failure check for projection is replaced by a spy on
  `pq.read_table`: pandas metadata is applied to every column, so a column
  that fails to decode fails with or without a projection.
- `parquet_directory` is not yet dispatched from `read_data`; that is the
  next task.

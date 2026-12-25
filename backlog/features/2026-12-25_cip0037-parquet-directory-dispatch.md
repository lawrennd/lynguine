---
id: "2026-12-25_cip0037-parquet-directory-dispatch"
title: "parquet_directory: read_data/write_data dispatch and reserved type"
status: "Completed"
priority: "High"
created: "2026-12-25"
last_updated: "2026-12-25"
category: "features"
related_cips: ["0037"]
owner: "Neil D. Lawrence"
dependencies: ["2026-12-25_cip0037-read-parquet-files"]
tags:
- backlog
- features
- access
- directory-reader
- parquet
---

# Task: parquet_directory — type dispatch, read-only, confinement

> **Note**: Implements CIP-0037, dispatch side.

## Description

- `read_data` gains a `parquet_directory` branch that calls the directory
  reader with `read_parquet_files`.
- Add `parquet_directory` to `RESERVED_IO_TYPES` in
  `lynguine/access/io_types.py`.
- `write_data` on the type raises a `ValueError` (`ReadOnlyIOTypeError`) naming the type and
  pointing to `type: parquet` for writing.
- Paths are resolved and confined as for the other directory readers, so a
  glob such as `../*/codebook.parquet` cannot read outside the declared
  roots.
- Check that `register_io_type("parquet_directory", ...)` is now refused,
  and search the plugins registered in the test suite and in referia for a
  collision.

## Acceptance Criteria

- [x] `read_data` with `type: parquet_directory` returns the expected frame
      for a tmp-dir with two files
- [x] `write_data` raises with the documented message
- [x] `register_io_type` refuses the name
- [x] A glob or directory escaping the allowed roots raises
      `PathEscapeError`
- [x] No registered plugin in lynguine or referia uses the name
- [x] Types that already work are unchanged (existing io tests green)

## Related

- CIP: 0037

## Progress Updates

### 2026-12-25

Task created with Ready status.

Completed. `read_data` dispatches `parquet_directory`; `write_data` raises
`ReadOnlyIOTypeError` before any reshape; the name is in
`RESERVED_IO_TYPES`. No plugin in lynguine, referia or vongole uses it.

Design change: projection `columns` is now read from source entries only.
Top-level `columns` already means "declared columns, created when missing"
(`finalize_data`, `_finalize_df`) and the Interface appends mapped names to
it, so using it as a projection would demand columns the files lack. The
CIP text is updated. Tests: 29 in `test_parquet_directory_reader.py` (25
skip without pyarrow); full suite 1786 passed.

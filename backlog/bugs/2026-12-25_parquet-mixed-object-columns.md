---
id: "2026-12-25_parquet-mixed-object-columns"
title: "Parquet write fails on object columns mixing int and str"
status: "Completed"
priority: "Medium"
created: "2026-12-25"
last_updated: "2026-12-25"
category: "bugs"
related_cips: ["0015"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- access
- parquet
---

# Task: Parquet write fails on object columns mixing int and str

## Description

Issue #144: `write_parquet` fails on an object column that mixes integers and
strings. `_object_column_to_arrow` calls `pa.array(series)`, pyarrow infers
`int64` from the first value, and the write stops with
`ArrowInvalid: Could not convert 'R16' with type str`. The error does not say
which column failed.

It arises in mlresearch/authorsite, where PMLR `volume` is `362` for most
volumes and `R16` for reissued ones, and `firstpage` and `lastpage` mix in the
same way. Stages `01_papers` and `02_authorships` write gzip JSON until this
is fixed.

## Acceptance Criteria

- [x] Output details can declare a column's stored type
- [x] The declaration uses the same `dtypes: [{field, type}]` form as csv reads
- [x] A declared `str_type` column writes mixed values as strings, keeping missing cells null
- [x] An undeclared column that pyarrow cannot convert raises an error naming the column and the remedy
- [x] An unknown type name raises
- [x] Full test suite passes

## Implementation Notes

The issue offered two fixes: coerce mixed columns to strings automatically,
or let the store declare types. We chose the declaration, following the
explicit-infrastructure tenet: nothing is converted unless the config says so.

Supported names are `str_type`, `int_type`, `float_type` and `bool_type`.
On parquet writes `int_type` maps to 64-bit integers, whereas csv reads map it
to pandas `Int32`; see `2026-12-25_int-type-width-differs-csv-parquet`.

Reading a `str_type` column back returns strings (`"362"`), so the integer
cells are not restored. This is the declared, lossy behaviour.

## Related

- Issue: #144
- PR: #147
- CIP-0015: declared store encodings

## Progress Updates

### 2026-12-25

Fixed and tested; PR #147 opened. Completed.

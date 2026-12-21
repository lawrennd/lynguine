---
id: "2026-12-20_parquet-write-numeric-fast-path"
title: "Fast parquet write path for numeric list columns (float32 block)"
status: "Completed"
priority: "High"
created: "2026-12-20"
last_updated: "2026-12-20"
category: "infrastructure"
related_cips: ["0015", "0014"]
owner: "lawrennd"
dependencies: []
tags:
- backlog
- infrastructure
- parquet
- performance
- pack
---

# Task: Fast parquet write path for numeric list columns

## Description

Writing the packed corpus (`records.parquet`, one row whose `embeddings` cell is
36,765 × 3072 floats, 113 million values) takes about 10 minutes in the
dods-pub-dialogue `02_embed` page (profiled 2026-12-20):

- about 230 s in `_cell_as_nested_list` plus `pa.array`, converting every float
  one at a time in Python and calling `pd.isna` on each;
- about 370 s in `pq.write_table` for the single huge row.

`_dataframe_to_arrow_table` should build `list<float32>` and
`list<list<float32>>` columns directly from numpy buffers, and the writer
should avoid work that cannot help on high-cardinality float data
(dictionary encoding, per-column statistics).

The read side already has a bulk path (CIP-001D).

A related, separate cost: vectors nested inside dict cells (phrase dicts in
`embeds.parquet`) are written by `pa.array` as float64, so the file is about
twice the size of the float32 pack. Out of scope here unless the fast path
makes it cheap.

## Acceptance Criteria

- [x] Numeric list columns are built from numpy float32 buffers without a per-element Python loop
- [x] Output is identical to the current writer: same Arrow types, nulls for missing cells, NaN elements still written as nulls, ragged and empty lists preserved
- [x] Cells that cannot take the fast path (NaN elements, non-numeric, mixed) fall back to the existing conversion
- [x] Writer options chosen from measurement (dictionary encoding and statistics for float list columns), with the timing recorded here
- [x] Round-trip tests for regular, ragged, empty, None and NaN cells at depth 1 and 2
- [x] Measured speed-up on a corpus-sized single-row pack recorded under Progress Updates

## Implementation Notes

`lynguine/access/io.py`: `_cell_as_nested_list`, `_list_column_arrow_types`,
`_dataframe_to_arrow_table`, `write_parquet`. Build the child array with
`pa.array(flat_float32)` and the offsets with
`pa.ListArray.from_arrays`, once per level. A regular 2-D cell is the common
case (`np.asarray(cell, dtype=np.float32)`); ragged rows concatenate their
lengths.

## Related

- CIP: 0015 (parquet stores), 0014 (explode / pack)
- Earlier: `2026-12-05_cip001d-bulk-parquet-nested-conversion` (read side)
- Consumer: dods-pub-dialogue `02_embed` Save

## Progress Updates

### 2026-12-20
Task created from profiling the 02_embed Save. Status In Progress; implementing on branch `cip0014-pack-explode`.

### 2026-12-20 (delivered)
Implemented in `lynguine/access/io.py` (`_numeric_list_column_to_arrow`, `_parquet_write_options`); tests in `tests/test_parquet_fast_write.py`.

Measurements:

- Synthetic 4000 x 3072 single-row block: `write_table` 2.54 s with dictionary encoding, 0.21 s without, 0.16 s without statistics as well. Building the Arrow array from a float32 buffer took 0.5 s.
- Real corpus pack (`records.parquet`, 36,765 x 3072): read 8 s, write 11 s (previously about 620 s). File 453 MB against 587 MB. The `embeddings` and all other list columns compare equal (`Table.column.equals`) to the original file; only `Name` differs, as `string` against `large_string`.
- Cells that do not qualify (NaN or None elements, non-numeric, wrong depth) take the previous conversion and give the same result.

Not done: vectors nested inside dict cells (phrase dicts in `embeds.parquet`) are still written as float64 by `pa.array`. Casting them to float32 would change stored values, so it needs a decision of its own; split out if wanted.

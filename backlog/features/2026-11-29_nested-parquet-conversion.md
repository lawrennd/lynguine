---
id: "2026-11-29_nested-parquet-conversion"
title: "Replace per-element nested parquet conversion with bulk conversion"
status: "Ready"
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
- parquet
---

# Task: Replace per-element nested parquet conversion with bulk conversion

> **Note**: Implements CIP-001D (Faster store loading: C YAML loader and parquet column projection).

## Description

`read_parquet` converts every list-valued column with `_python_lists_from_parquet`, which calls `_cell_from_arrow` recursively per element. On a one-row table whose `embeddings` cell is 10,000 x 1,536 floats, this takes about 96% of the read time. Replace it with a bulk conversion (`ndarray.tolist()` per row, or Arrow `to_pylist`) that returns the same Python values.

## Acceptance Criteria

- [ ] Converted values equal the current output on: nested float vectors, string lists, int lists, `None` cells, empty lists, ragged inner lists, mixed `None` inside lists, NaN floats
- [ ] Python types match (`list`, `float`, `int`, `str`, `None`); no NumPy scalars leak
- [ ] Benchmark shows the speed-up on the `parquet_pack` case
- [ ] `poetry run pytest` passes

## Implementation Notes

Measured on the benchmark fixture (10,000 x 1,536 float64; machine overloaded, so use the ratios): current `_python_lists_from_parquet` 26.5 s; `[row.tolist() for row in cell]` 2.7 s; `np.stack(rows).tolist()` 3.4 s; `table.column(...).to_pylist()[0]` 3.2 s. All three equal the current output on this fixture. The simplest one (`row.tolist()`) is the first candidate. It will not handle ragged rows through `np.stack`, so keep a per-row fallback.

`pq.read_table` (1.5 s) and `to_pandas` (0.3 s) are not the cost.

## Related

- CIP: 001D

## Progress Updates

### 2026-11-29
Created after profiling the benchmark case; promoted ahead of column projection because it speeds every parquet read, including stages that need all columns.

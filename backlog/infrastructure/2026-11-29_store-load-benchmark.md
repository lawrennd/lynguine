---
id: "2026-11-29_store-load-benchmark"
title: "Add a store-loading benchmark and record the baseline"
status: "Completed"
priority: "High"
created: "2026-11-29"
last_updated: "2026-11-29"
category: "infrastructure"
related_cips: ["001D"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- infrastructure
- performance
- yaml
- parquet
---

# Task: Add a store-loading benchmark and record the baseline

> **Note**: Implements CIP-001D (Faster store loading: C YAML loader and parquet column projection).

## Description

Add a benchmark script, outside the default test run, that times `read_yaml` and `read_parquet` on generated fixtures: a large sequence-of-mappings YAML file (a few MB and a ~15 MB case) and a one-row parquet file with a wide nested float column (order of 100 MB). Record baseline times in this task.

## Acceptance Criteria

- [x] Benchmark script generates fixtures deterministically and does not touch private data
- [x] Baseline times recorded here, with machine and load noted
- [x] Script reusable for the before/after comparison

## Implementation Notes

Reference sizes and timings are in CIP-001D (Motivation). Keep the fixtures out of git.

## Related

- CIP: 001D

## Progress Updates

### 2026-11-29
Task created from accepted CIP-001D.

### 2026-11-29 — Script and baseline

Script: `scripts/benchmark_store_loading.py` (synthetic fixtures in a
temporary directory, deterministic seed, `--json` output, `--repeat`).
Run from the repository root so the checked-out `lynguine` is imported.

Baseline, `--repeat 3`, default sizes, macOS arm64, 8 CPUs, Python 3.13.1,
PyYAML 6.0.3 with libyaml. **Load average was 12.5 on 8 CPUs** (another
test job running), so absolute times are inflated; compare ratios, and
re-run on an idle machine before quoting figures.

| Case | Size | lynguine | raw | note |
|---|---|---|---|---|
| `read_yaml` small | 2.9 MB | 9.7 s (min) | 12.4 s `SafeLoader`, 1.3 s `CSafeLoader` | lynguine tracks the pure-Python loader |
| `read_yaml` large | 11.8 MB | 44.7 s | 51.0 s `SafeLoader`, 5.0 s `CSafeLoader` | ~9–10x for `CSafeLoader` |
| `read_parquet` all columns | 169 MB | 11.5 s | 0.43 s pyarrow | ~27x |
| `read_parquet` + `select_columns` subset | 169 MB | 11.3 s | 0.00 s pyarrow subset | projection saves nothing today |

Reading: the synthetic results reproduce the real-corpus pattern in
CIP-001D (YAML ~10x from the loader; parquet reads dominated by the nested
conversion and unaffected by `select_columns`). Note the parquet gap is
27x here even for all columns, so the nested conversion
(`_python_lists_from_parquet` / `_cell_from_arrow`) is a larger cost than
CIP-001D assumed; the "array-preserving conversion" follow-up in the
`writes-and-nested-conversion` task should be profiled early, not last.

Raw JSON: not committed (machine-specific). Re-run with `--json`.

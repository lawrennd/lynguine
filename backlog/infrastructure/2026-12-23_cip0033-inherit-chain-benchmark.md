---
id: "2026-12-23_cip0033-inherit-chain-benchmark"
title: "Benchmark a multi-hop inherit chain with a wide parquet store"
status: "Completed"
priority: "Medium"
created: "2026-12-23"
last_updated: "2026-12-25"
category: "infrastructure"
related_cips: ["0033"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- infrastructure
- performance
- inherit
---

# Task: Benchmark a multi-hop inherit chain with a wide parquet store

> **Note**: Implements CIP-0033 (Column projection through inherit).

## Description

Extend the CIP-001D store-load benchmark with a three-hop inherit chain
(A → B → C) whose first stage has a wide parquet store (for example, a
10,000 x 1,536 `embeddings` column plus a few narrow columns). Time
`CustomDataFrame.from_flow` on stage C. Record the baseline before any
CIP-0033 code lands, and re-run it after the other tasks to fill in the
before and after in the CIP.

## Acceptance Criteria

- [x] Benchmark builds its fixtures in a temporary directory and is not
      part of the default test run
- [x] Baseline timing for stage C recorded in the CIP (min of 3 runs)
- [x] Re-run with `inherit.select_columns` and with `inherit.ignore_columns`
      recorded in the CIP after the push-down task lands
- [x] Memory (frame width) reported alongside time

## Implementation Notes

Reuse the fixture helpers and script layout from the CIP-001D benchmark
(`backlog/infrastructure/2026-11-29_store-load-benchmark.md`).

## Related

- CIP: 0033
- CIP-001D benchmark task: `2026-11-29_store-load-benchmark`

## Progress Updates

### 2026-12-23

Task created with Ready status.

### 2026-12-25

Added `scripts/benchmark_inherit_chain.py` (reuses `machine_info` and
`time_call` from `scripts/benchmark_store_loading.py`). Chain A → B → C:
A reads a 10,000-row parquet store with a 1,536-float `embedding` per row
plus `title` and `score` (123.4 MB) and outputs `cluster`; B adds `label`;
C adds `note`. Baseline for `from_flow` on C, min of 3: about 1.0 s,
127 MB, width 6, for all three variants (`select` and `ignore` are not yet
honoured). Load average was about 11 on 8 CPUs. Stays In Progress until
the re-run after the push-down task.

Re-run after the push-down task (load average about 3.5 on 8 CPUs), min
of 3: `full` 0.85 s, 127.1 MB, width 6; `select` (`[title, score, label]`)
0.28 s, 3.5 MB, width 4; `ignore` (`[embedding]`) 0.28 s, 3.5 MB, width 5.
The parquet read drops to `Name`, `title`, `score`; the remaining time is
parsing the two 10,000-row YAML stores. Recorded in the CIP.

---
id: "2026-11-29_store-load-benchmark"
title: "Add a store-loading benchmark and record the baseline"
status: "Ready"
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

- [ ] Benchmark script generates fixtures deterministically and does not touch private data
- [ ] Baseline times recorded here, with machine and load noted
- [ ] Script reusable for the before/after comparison

## Implementation Notes

Reference sizes and timings are in CIP-001D (Motivation). Keep the fixtures out of git.

## Related

- CIP: 001D

## Progress Updates

### 2026-11-29
Task created from accepted CIP-001D.

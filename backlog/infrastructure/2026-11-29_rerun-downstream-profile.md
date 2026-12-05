---
id: "2026-11-29_rerun-downstream-profile"
title: "Re-run benchmark and dods-ai-dialogue profile; record results in CIP"
status: "Completed"
priority: "Low"
created: "2026-11-29"
last_updated: "2026-12-05"
category: "infrastructure"
related_cips: ["001D"]
owner: "Neil D. Lawrence"
dependencies: ["2026-11-29_csafeloader-yaml-reads","2026-11-29_parquet-column-projection","2026-11-29_writes-and-nested-conversion","2026-11-29_nested-parquet-conversion"]
tags:
- backlog
- infrastructure
- performance
- yaml
- parquet
---

# Task: Re-run benchmark and dods-ai-dialogue profile; record results in CIP

> **Note**: Implements CIP-001D (Faster store loading: C YAML loader and parquet column projection).

## Description

After the changes, re-run the synthetic benchmark and the dods-ai-dialogue per-store profile (its backlog task `2026-11-28_profile-stage-loads`) and record before/after in CIP-001D.

## Acceptance Criteria

- [x] Benchmark before/after recorded
- [x] Downstream per-store times recorded for chunks, phrases, grounds, turns, scores and records
- [x] CIP-001D implementation status updated

## Implementation Notes

Compare on the same machine with no competing load.

## Related

- CIP: 001D

## Progress Updates

### 2026-11-29
Task created from accepted CIP-001D.

### 2026-12-05
Re-ran `scripts/benchmark_store_loading.py --repeat 3` and timed
`lynguine.access.io.read_yaml` / `read_parquet` on
`/Users/neil/mlatcl/dods-ai-dialogue/_data/corpus`. Results recorded in
CIP-001D. Status → Completed.

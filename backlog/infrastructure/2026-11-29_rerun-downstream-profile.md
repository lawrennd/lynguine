---
id: "2026-11-29_rerun-downstream-profile"
title: "Re-run benchmark and dods-ai-dialogue profile; record results in CIP"
status: "Proposed"
priority: "Low"
created: "2026-11-29"
last_updated: "2026-11-29"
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

- [ ] Benchmark before/after recorded
- [ ] Downstream per-store times recorded for chunks, phrases, grounds, turns, scores and records
- [ ] CIP-001D implementation status updated

## Implementation Notes

Compare on the same machine with no competing load.

## Related

- CIP: 001D

## Progress Updates

### 2026-11-29
Task created from accepted CIP-001D.

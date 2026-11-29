---
id: "2026-11-29_writes-and-nested-conversion"
title: "Measure YAML writes and nested parquet conversion; decide on follow-ups"
status: "Proposed"
priority: "Medium"
created: "2026-11-29"
last_updated: "2026-11-29"
category: "features"
related_cips: ["001D"]
owner: "Neil D. Lawrence"
dependencies: ["2026-11-29_csafeloader-yaml-reads","2026-11-29_parquet-column-projection"]
tags:
- backlog
- features
- performance
- yaml
- parquet
---

# Task: Measure YAML writes and nested parquet conversion; decide on follow-ups

> **Note**: Implements CIP-001D (Faster store loading: C YAML loader and parquet column projection).

## Description

Resolve the CIP-001D open questions with measurements: (1) is `CSafeDumper` output byte-identical to the current `safe_dump` settings, and how much faster is it; (2) does an array-preserving `.tolist()` in `_cell_from_arrow` return identical values and remove a significant remaining cost.

## Acceptance Criteria

- [ ] Write timings and byte-comparison recorded
- [ ] `CSafeDumper` adopted only if output is byte-identical
- [ ] Nested conversion change adopted only if values are identical and the gain is significant
- [ ] Decisions recorded in this task and in CIP-001D

## Implementation Notes

Stores are committed and diffed, so any change in written formatting is a compatibility break.

## Related

- CIP: 001D

## Progress Updates

### 2026-11-29
Task created from accepted CIP-001D.

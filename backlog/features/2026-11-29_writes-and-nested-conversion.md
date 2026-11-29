---
id: "2026-11-29_writes-and-nested-conversion"
title: "Measure YAML writes; decide on CSafeDumper"
status: "Proposed"
priority: "Low"
created: "2026-11-29"
last_updated: "2026-11-29"
category: "features"
related_cips: ["001D"]
owner: "Neil D. Lawrence"
dependencies: ["2026-11-29_csafeloader-yaml-reads"]
tags:
- backlog
- features
- performance
- yaml
- parquet
---

# Task: Measure YAML writes; decide on CSafeDumper

> **Note**: Implements CIP-001D (Faster store loading: C YAML loader and parquet column projection).

## Description

Resolve the CIP-001D open question on writes: is `CSafeDumper` output byte-identical to the current `safe_dump` settings, and how much faster is it. (The nested parquet conversion question moved to `2026-11-29_nested-parquet-conversion`.)

## Acceptance Criteria

- [ ] Write timings and byte-comparison recorded
- [ ] `CSafeDumper` adopted only if output is byte-identical
- [ ] Decision recorded in this task and in CIP-001D

## Implementation Notes

Stores are committed and diffed, so any change in written formatting is a compatibility break.

## Related

- CIP: 001D

## Progress Updates

### 2026-11-29
Task created from accepted CIP-001D.

### 2026-11-29
Scope narrowed: nested parquet conversion split into its own task; priority lowered to Low. (Filename keeps the original slug so existing links stay valid.)

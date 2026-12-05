---
id: "2026-12-05_cip001d-bulk-parquet-nested-conversion"
title: "CIP-001D: Bulk nested-cell conversion for parquet reads"
status: "Abandoned"
priority: "High"
created: "2026-12-05"
last_updated: "2026-12-05"
category: "infrastructure"
related_cips: ["001D"]
owner: "lawrennd"
dependencies: []
tags:
- backlog
- infrastructure
- cip001d
- parquet
- performance
---

# Task: Bulk `_python_lists_from_parquet` conversion

## Description

Replace per-element recursive `_cell_from_arrow` cost on large nested float columns with a bulk path (`ndarray.tolist()` / row `.tolist()`), preserving Python scalars and handling None, empty, ragged, mixed-None, and NaN cells.

## Acceptance Criteria

- [ ] Numeric ndarray cells convert via bulk `tolist` (no NumPy scalars left in output)
- [ ] None / empty / ragged / mixed-None / NaN cases match prior semantics
- [ ] Unit tests cover the cases in CIP-001D §3
- [ ] Existing parquet store tests pass

## Implementation Notes

Do this before column projection so every full-table parquet read benefits.

## Related

- CIP: 001D

## Progress Updates

### 2026-12-05

Task created with CIP-001D backlog breakdown.

### 2026-12-05

Abandoned: superseded by the 2026-11-29 CIP-001D backlog already implemented on this worktree.

---
id: "2026-12-05_cip001d-parquet-column-projection"
title: "CIP-001D: Parquet select_columns projection at read time"
status: "Abandoned"
priority: "High"
created: "2026-12-05"
last_updated: "2026-12-05"
category: "infrastructure"
related_cips: ["001D"]
owner: "lawrennd"
dependencies:
- "2026-12-05_cip001d-bulk-parquet-nested-conversion"
tags:
- backlog
- infrastructure
- cip001d
- parquet
- select-columns
---

# Task: Parquet column projection via select_columns

## Description

When `select_columns` is declared on a parquet source, pass `columns=` to `pq.read_table` (always include the index column). Keep post-load `select_columns` as the final check; missing columns raise a clear error naming the column and available columns.

## Acceptance Criteria

- [ ] `read_parquet` honours `select_columns` (plus index) at I/O time
- [ ] Subset read equals full read then select
- [ ] Missing-column error text includes the missing name
- [ ] Post-load `finalize_data` select still works

## Implementation Notes

Depends on bulk conversion so projected nested columns stay fast.

## Related

- CIP: 001D

## Progress Updates

### 2026-12-05

Task created with CIP-001D backlog breakdown.

### 2026-12-05

Abandoned: superseded by the 2026-11-29 CIP-001D backlog already implemented on this worktree.

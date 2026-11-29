---
id: "2026-11-29_parquet-column-projection"
title: "Make select_columns limit parquet reads"
status: "Proposed"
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
- yaml
- parquet
---

# Task: Make select_columns limit parquet reads

> **Note**: Implements CIP-001D (Faster store loading: C YAML loader and parquet column projection).

## Description

Have `read_parquet` pass `select_columns` to `pq.read_table(columns=...)`, always including the declared index column, and run `_python_lists_from_parquet` only on columns that were read. Keep the post-load `select_columns` step as a final check with a clear missing-column error.

## Acceptance Criteria

- [ ] Subset read equals full read followed by selection
- [ ] Index column always present
- [ ] Missing column error names the column and the available columns
- [ ] Callers relying on `add_columns` with `select_columns` checked (CIP-001D open question)
- [ ] Benchmark shows the speed-up on the wide-column fixture
- [ ] `poetry run pytest` passes

## Implementation Notes

The index is a parquet column or the pandas index depending on how the file was written; handle both.

## Related

- CIP: 001D

## Progress Updates

### 2026-11-29
Task created from accepted CIP-001D.

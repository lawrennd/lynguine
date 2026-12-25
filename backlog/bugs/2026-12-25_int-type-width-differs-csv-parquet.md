---
id: "2026-12-25_int-type-width-differs-csv-parquet"
title: "int_type means Int32 on csv reads but int64 on parquet writes"
status: "Proposed"
priority: "Low"
created: "2026-12-25"
last_updated: "2026-12-25"
category: "bugs"
related_cips: ["0015"]
owner: "Neil D. Lawrence"
dependencies:
- "2026-12-25_parquet-mixed-object-columns"
tags:
- backlog
- access
- parquet
- csv
---

# Task: int_type means Int32 on csv reads but int64 on parquet writes

## Description

The `dtypes` entry `type: int_type` maps to pandas `Int32Dtype` when reading
csv (`extract_dtypes` in `lynguine/access/io.py`) and to Arrow `int64` when
writing parquet (PR #147). A config that uses the same declaration on both
sides gets different widths, and a csv value above 2,147,483,647 fails on read
but writes fine.

## Acceptance Criteria

- [ ] One documented width for `int_type` on all readers and writers, or
      explicit names such as `int32_type` and `int64_type`
- [ ] Existing csv configs keep working, or the change is noted in the changelog
- [ ] Tests cover the chosen width on csv read and parquet write

## Implementation Notes

Changing the csv side to `Int64` is the smaller change for users, since it
only widens. Adding explicit width names is more explicit but adds names.

## Related

- PR: #147
- Issue: #144

## Progress Updates

### 2026-12-25

Task created (Proposed).

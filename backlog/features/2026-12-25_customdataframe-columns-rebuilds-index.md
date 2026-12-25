---
id: "2026-12-25_customdataframe-columns-rebuilds-index"
title: "CustomDataFrame.columns builds a new pandas Index on every access"
status: "Proposed"
priority: "Low"
created: "2026-12-25"
last_updated: "2026-12-25"
category: "features"
related_cips: ["0034"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- assess
- performance
---

# Task: CustomDataFrame.columns builds a new pandas Index on every access

## Description

`CustomDataFrame.columns` concatenates the column labels of every store and
returns a new `pd.Index` each time. The compute path reads it for membership
tests: 19 times per row for one compute with four `row_args` (in
`resolve_kwargs`, `plan`, `set_column` and `ismutable`).

Under cProfile this looked like most of the per-row cost. In plain timings,
caching it saved little on a five-column frame, but the cost grows with
the number of stores and columns.

## Acceptance Criteria

- [ ] Hot-path membership checks no longer build a `pd.Index`
- [ ] Either a cheap `has_column` helper or a cache invalidated on every store change
- [ ] Per-row timing recorded on a frame with at least 50 columns, before and after
- [ ] Full test suite passes

## Implementation Notes

A helper that checks each store's columns directly needs no invalidation and
is the safer first step. A cached `columns` would have to be invalidated by
every path that adds, drops or renames columns in any store.

## Related

- Issue: #145
- Found while profiling for PR #146

## Progress Updates

### 2026-12-25

Task created (Proposed).

---
id: "2026-12-05_cip0011-crossnotes-cip0010-read-series"
title: "CIP-0011: Cross-notes for CIP-0010 and read_series compute placement"
status: "Completed"
priority: "Medium"
created: "2026-12-05"
last_updated: "2026-12-05"
category: "documentation"
related_cips: ["0011", "0010"]
owner: "lawrennd"
dependencies:
- "2026-12-05_cip0011-engine-phase-orchestration"
tags:
- backlog
- documentation
- cip0011
- cip0010
- read-series
---

# Task: Cross-notes — CIP-0010 / read_series

> CIP-0011 step 5 — keep reshape CIPs honest about compute phases.

## Description

Update CIP-0010 implementation notes (and any `read_series` comments/docs pointers) so nested/outer thin access `compute` vs assess `postcompute` placement matches decisions 2A and 6:

- Wide flatten may use thin nested/outer `compute` without waiting for CIP-0011 Close.
- Docs and CIP-0010 must **not** claim honest `postcompute` until CIP-0011 is Implemented/Closed.
- After engine lands: document the composition rule (nested access compute before widen; assess postcompute after).

## Acceptance Criteria

- [x] CIP-0010 notes distinguish thin nested/outer compute from assess postcompute
- [x] `read_series` interaction called out (reference from CIP-0011 References is enough if code comments updated)
- [x] No remaining claim that unwired `postcompute` already works for flatten designs

## Implementation Notes

- CIP-0010 Notes + Accepted API placement; `read_series` docstring; CIP-0007 table row

## Related

- CIP: 0011, 0010
- Depends on: `2026-12-05_cip0011-engine-phase-orchestration`

## Progress Updates

### 2026-12-05

Task created on CIP-0011 backlog breakdown.

### 2026-12-05 (later)

Cross-notes landed with docs task on `cip0011-compute-phase-wiring`.

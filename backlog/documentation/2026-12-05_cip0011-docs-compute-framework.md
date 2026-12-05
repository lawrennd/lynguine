---
id: "2026-12-05_cip0011-docs-compute-framework"
title: "CIP-0011: Align compute_framework docs and CIP-0007 phase claims"
status: "Completed"
priority: "Medium"
created: "2026-12-05"
last_updated: "2026-12-05"
category: "documentation"
related_cips: ["0011", "0007"]
owner: "lawrennd"
dependencies:
- "2026-12-05_cip0011-engine-phase-orchestration"
tags:
- backlog
- documentation
- cip0011
- compute-framework
---

# Task: Docs — honest three-phase compute contract

> CIP-0011 step 6 (pre-close docs). Formal compression after Close is separate.

## Description

Update `docs/compute_framework.md` and CIP-0007 references so they match the wired contract:

- `run` = single-phase; pipeline / `run_all(pre=, post=)` for three-phase
- Access finalize = thin; assess-only for `column_args` / phases
- Dual concept: referia score-item hooks vs interface phase keys (point to referia docs once hooks land)

Do **not** mark CIP-0011 `compressed: true` here — that waits for Close + compression pass.

## Acceptance Criteria

- [x] `docs/compute_framework.md` matches implemented API (no over-claim of phase dispatch on `run`)
- [x] CIP-0007 text that assumes three-phase points at CIP-0011 / real methods
- [x] Brief release-note style blurb suitable for changelog (configs with silent `postcompute` now run)

## Implementation Notes

- Execution model: `run_pipeline`, `run_all` variants, single-phase `run`
- Dual UI-hook vs interface-phase called out; access thin policy documented

## Related

- CIP: 0011, 0007
- Depends on: `2026-12-05_cip0011-engine-phase-orchestration`
- Companion: referia `2026-12-05_lynguine-cip0011-phase-api-hooks`

## Progress Updates

### 2026-12-05

Task created on CIP-0011 backlog breakdown.

### 2026-12-05 (later)

Docs + CIP-0007 pointers updated on `cip0011-compute-phase-wiring`.

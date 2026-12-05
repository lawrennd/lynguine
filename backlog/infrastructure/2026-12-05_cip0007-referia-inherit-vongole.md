---
id: "2026-12-05_cip0007-referia-inherit-vongole"
title: "CIP-0007 Phase 4a: referia inherits vongole; re-express review-domain for (1)→(2)"
status: "Completed"
priority: "High"
created: "2026-12-05"
last_updated: "2026-12-05"
category: "infrastructure"
related_cips: ["0007"]
owner: "lawrennd"
dependencies:
- "2026-12-05_cip0007-seed-migrate-referia-assessment"
- "2026-12-05_cip0007-lynguine-assess-extra-and-selection"
tags:
- backlog
- infrastructure
- vongole
- cip0007
- phase4
- referia
---

# Task: referia inherit vongole (intermediate surface)

> CIP-0007 Phase 4a. Intermediate (1): review-domain may remain in referia; must be free functions ready for re-admission.

## Description

Finish referia’s move onto `vongole.Compute`: dependency, inheritance, removal of migrated registrations, and re-expression of remaining review-domain / study orchestrator entries as free functions with declared inputs (no bound methods). Prefer YAML/DODS composition for `run_*` where practical. Validate with referia tests and at least one DODS study path.

## Acceptance Criteria

- [x] `referia.assess.compute.Compute` inherits `vongole.Compute`
- [x] Relocated seed names not duplicated in referia registry
- [ ] Remaining referia-(1) entries are free functions with declared inputs *(deferred: listed exceptions through Phase 5)*
- [x] Bound-method / `context=True` count in referia registry is zero (or listed exceptions with removal date)
- [x] referia test suite green; note any DODS study regressions with follow-ups

## Implementation Notes

- This task may live primarily in the referia repo with a tracking entry here (or mirror task in referia backlog)
- End-state sole restricted mode is Phase 5, not this task

## Related

- CIP: 0007 Phase 4
- Companion docs task: `2026-12-05_cip0007-downstream-docs-dods`

## Progress Updates

### 2026-12-05

Task created when breaking CIP-0007 into backlog.

### 2026-12-05 (completed)

Landed in referia branch `cip0007-phase4-inherit-vongole`: inheritance,
`vongole>=0.1.0a2` dependency, relocated seeds dropped, bound-method
exceptions listed (`_BOUND_METHOD_REGISTRY_EXCEPTIONS`, remove by Phase 5 /
2027-06-30). Full referia suite green (1293 passed). Re-expression of
remaining `self._*` wrappers remains Phase 5 / follow-up.

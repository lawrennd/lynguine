---
id: "2026-12-05_restricted-referia-mode-definition"
title: "Define restricted referia mode (access + vongole-only compute)"
status: "Completed"
priority: "High"
created: "2026-12-05"
last_updated: "2026-12-05"
category: "infrastructure"
related_cips: ["0007"]
owner: "lawrennd"
dependencies:
- "2026-10-18_inventory-referia-compute-for-vongole"
tags:
- backlog
- infrastructure
- vongole
- referia
- restricted-mode
---

# Task: Define restricted referia mode

> Phase 0 for CIP-0007. Spec how restricted mode works; implementation follows in Phase 3+.

## Description

Define **restricted referia**: a mode that only runs

1. lynguine access-level compute, and
2. vongole-registered assessment components.

This mode is the verification harness environment and the **eventual sole mode** (CIP-0007 end state). Intermediate (1) may keep unrestricted referia compute in parallel.

Capture: config flag / profile name, error behaviour when a non-admitted function is referenced, relationship to YAML `compute:` / `precompute` / `postcompute`, and sequencing relative to vongole bootstrap.

## Acceptance Criteria

- [x] Written definition in `cip/cip0007/restricted-referia.md` (or CIP section)
- [x] States intermediate parallel vs sole-mode end state
- [x] Names how harness tests invoke the mode
- [x] No requirement to flip production defaults in this task

## Related

- CIP: 0007
- Companion: `2026-12-05_vongole-verification-tempering-sketch`
- Spec: [`cip/cip0007/restricted-referia.md`](../../cip/cip0007/restricted-referia.md)

## Progress Updates

### 2026-12-05

Task created on CIP-0007 Accept.

### 2026-12-05 (complete)

Signed off `cip/cip0007/restricted-referia.md`: profile id `restricted`, explicit selection, fail-closed errors, parallel vs sole sequencing, vongole harness without referia, evidence minima linked to verification note. Task → Completed.

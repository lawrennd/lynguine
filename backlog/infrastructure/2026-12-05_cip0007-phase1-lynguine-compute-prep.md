---
id: "2026-12-05_cip0007-phase1-lynguine-compute-prep"
title: "CIP-0007 Phase 1: Prepare lynguine for vongole (DI, deps, tests)"
status: "Ready"
priority: "High"
created: "2026-12-05"
last_updated: "2026-12-05"
category: "infrastructure"
related_cips: ["0007"]
owner: "lawrennd"
dependencies:
- "2026-10-18_inventory-referia-compute-for-vongole"
- "2026-12-05_vongole-verification-tempering-sketch"
- "2026-12-05_restricted-referia-mode-definition"
tags:
- backlog
- infrastructure
- vongole
- cip0007
- phase1
---

# Task: Phase 1 — lynguine compute preparation

> CIP-0007 Phase 1. No vongole package yet — prepare lynguine so apps can select a compute engine explicitly.

## Description

Audit and loosen coupling so `CustomDataFrame` / `finalize_data` can take an injected compute engine, utilities are clearly access vs assessment, and storage tests run without assessment deps. This unblocks Phase 2–3 without changing the public “engine stays in lynguine” contract.

Also record the CIP-0011 gate: either honest three-phase wiring is Accepted/in progress, or CIP-0007’s phase assumptions are explicitly revised to match current behaviour.

## Acceptance Criteria

- [ ] Dependency map of access / assess / compute / util (and referia assessment touchpoints) checked into `cip/cip0007/` or this task
- [ ] `CustomDataFrame` / `finalize_data` accept optional compute engine (or documented DI design landed in code)
- [ ] Access-level utils vs assessment-bound utils marked; no new circular deps
- [ ] Storage/access tests run without vongole; compute engine tests remain green
- [ ] CIP-0011 status noted: prerequisite progress or explicit contract revision linked from CIP-0007

## Implementation Notes

- Do **not** stub away `lynguine.assess.compute.Compute`
- Prefer feature flags only if needed for gradual rollout
- Follow [`cip/cip0007/verification.md`](../../cip/cip0007/verification.md) for what must stay injectable later

## Related

- CIP: 0007 Phase 1
- Prerequisite CIP: 0011

## Progress Updates

### 2026-12-05

Task created when breaking CIP-0007 into backlog.

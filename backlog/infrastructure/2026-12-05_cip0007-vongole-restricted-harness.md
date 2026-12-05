---
id: "2026-12-05_cip0007-vongole-restricted-harness"
title: "CIP-0007 Phase 2d: Restricted harness in vongole (no referia dependency)"
status: "Completed"
priority: "High"
created: "2026-12-05"
last_updated: "2026-12-05"
category: "infrastructure"
related_cips: ["0007"]
owner: "lawrennd"
dependencies:
- "2026-12-05_cip0007-register-component-admission-api"
- "2026-12-05_restricted-referia-mode-definition"
tags:
- backlog
- infrastructure
- vongole
- cip0007
- phase2
- harness
---

# Task: Vongole restricted harness

> CIP-0007 Phase 2d. Evidence L1 runs here; production sole-mode flip is Phase 5.

## Description

Implement a harness that executes admitted components on plain lynguine frames and fixture stores under the restricted profile (lynguine access + vongole-admitted only). No referia import. Support recorded-response replay hooks for `external` (LLM) components.

## Acceptance Criteria

- [ ] Harness runs without referia installed
- [ ] Rejects / fails clearly on non-admitted function names
- [ ] Fixture-store pattern documented and used for at least one pure and one read-io (or access) case
- [ ] Hook or stub path for recorded LLM responses documented
- [ ] CI job (in vongole) runs harness smoke + a sample of seed L1 tests once seeds exist

## Implementation Notes

- Align profile naming with `2026-12-05_restricted-referia-mode-definition`
- May land before full seed migration using a tiny fixture component set

## Related

- CIP: 0007 Phase 2 / Phase 3
- Design: `cip/cip0007/verification.md`

## Progress Updates

### 2026-12-05

Task created when breaking CIP-0007 into backlog.

### 2026-12-05 (vongole CIP-0001)

Completed in `lawrennd/vongole` `0.1.0a2` (commit on vongole main). Cross-track with vongole CIP-0001 backlog.

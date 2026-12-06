---
id: "2026-12-06_cip001F-named-multi-output"
title: "CIP-001F Phase 1: named multi-output + contract tests"
status: "Ready"
priority: "High"
created: "2026-12-06"
last_updated: "2026-12-06"
category: "infrastructure"
related_cips: ["001F"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- compute
- multi-output
- cip001F
---

# Task: CIP-001F Phase 1 — named multi-output + contract tests

## Description

Implement named Mapping / dataclass multi-output assignment in
`lynguine.assess.compute.Compute.run` (and shared helpers used by
`run_pipeline`). Keep tuple / list returns positional. Land contract tests
before or with the behaviour change.

## Acceptance Criteria

- [ ] Mapping / dataclass return assigns to configured `field` list by **name**
- [ ] Missing configured field name → clear error (expected vs provided)
- [ ] Extra Mapping keys are **ignored** (Accept 2026-12-06)
- [ ] Tuple / list multi-output remains positional (existing goldens green)
- [ ] Single-field entries unchanged
- [ ] Contract unit tests cover Mapping success, missing-key fail, tuple regression

## Implementation Notes

- See CIP-001F Capability 1; touch `lynguine/assess/compute.py` (~401–495 today)
- Do not change three-phase dispatch (CIP-0011)

## Related

- CIP: 001F
- Blocks: CIP-001F coercion + memo tasks; vongole CIP-0005 Phase 3

## Progress Updates

### 2026-12-06

Task created (Ready) on CIP-001F Accept.

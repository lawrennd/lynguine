---
id: "2026-12-05_cip0007-register-component-admission-api"
title: "CIP-0007 Phase 2b: Implement register_component admission API (L0/L1 gates)"
status: "Completed"
priority: "High"
created: "2026-12-05"
last_updated: "2026-12-05"
category: "infrastructure"
related_cips: ["0007"]
owner: "lawrennd"
dependencies:
- "2026-12-05_cip0007-bootstrap-vongole-repo"
- "2026-12-05_vongole-verification-tempering-sketch"
tags:
- backlog
- infrastructure
- vongole
- cip0007
- phase2
- verification
---

# Task: register_component admission API

> CIP-0007 Phase 2b. Implement the registry model from `cip/cip0007/verification.md`.

## Description

Land `register_component` (or equivalent) so admitted components separate identity, spec, implementation(s), and evidence. Initial gates: L0 declared spec, L1 property tests + restricted-harness hooks, import allowlist, reject shadowing / `"context": True` / bound methods. Human spec sign-off required for science-facing components.

## Acceptance Criteria

- [ ] Admission API validates machine-readable specs (signature modes, effect class, extras)
- [ ] Rejects name shadowing across lynguine / vongole / app registries
- [ ] Rejects bound methods and `context=True` registrations
- [ ] Records evidence tuples `(level, gate id, gate version, date, artefact)` per implementation
- [ ] Unit tests cover accept/reject paths without requiring full seed migration
- [ ] Behaviour matches [`cip/cip0007/verification.md`](../../cip/cip0007/verification.md) “Initial admission”

## Implementation Notes

- Spec format open questions in the verification note may be resolved minimally (YAML/JSON schema) in this task
- Evidence storage location: decide (in-package vs sidecar) and document
- L2–L4 are out of scope except hooks/extension points

## Related

- CIP: 0007 Phase 2
- Design: `cip/cip0007/verification.md`

## Progress Updates

### 2026-12-05

Task created when breaking CIP-0007 into backlog.

### 2026-12-05 (vongole CIP-0001)

Completed in `lawrennd/vongole` `0.1.0a2` (commit on vongole main). Cross-track with vongole CIP-0001 backlog.

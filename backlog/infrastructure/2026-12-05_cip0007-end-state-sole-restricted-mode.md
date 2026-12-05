---
id: "2026-12-05_cip0007-end-state-sole-restricted-mode"
title: "CIP-0007 Phase 5: End state (2) — sole restricted mode and stable admission API"
status: "Completed"
priority: "High"
created: "2026-12-05"
last_updated: "2026-12-05"
category: "infrastructure"
related_cips: ["0007", "001E"]
owner: "lawrennd"
dependencies:
- "2026-12-05_cip0007-referia-inherit-vongole"
- "2026-12-05_cip0007-lynguine-assess-extra-and-selection"
tags:
- backlog
- infrastructure
- vongole
- cip0007
- phase5
---

# Task: Phase 5 — end state (2)

> CIP-0007 Phase 5. One YAML-callable admission path; restricted mode becomes sole.

## Description

Re-admit or drop every remaining referia YAML-callable function through vongole; deprecate then remove unrestricted mode; publish stable vongole (admission API + spec format stable). Gate tightening L2→L4 continues beyond this CIP per the verification note.

## Acceptance Criteria

- [x] referia YAML-callable surface ≡ vongole registry ∪ lynguine access compute
- [x] Unrestricted / parallel referia admission removed
- [x] Restricted mode is default then sole (with migration notes)
- [ ] vongole 1.0 (or agreed stable) released with documented admission API *(optional; trails CIP-001E)*
- [x] Retired aliases (`liquid`, `addsupervisor`, …) gone from YAML compute
- [x] CIP-001E Closed; CIP-0007 Phase 5 compute-surface checklist complete *(publish/docs/gates remain open on CIP-0007)*

## Related

- CIP: 0007 Phase 5
- Program: CIP-001E (Closed)
- Design: `cip/cip0007/verification.md`

## Progress Updates

### 2026-12-05

Task created when breaking CIP-0007 into backlog. Deferred until Phase 4 complete.

### 2026-12-05 (CIP-001E Accept)

Raised to In Progress / High. Program delivery via CIP-001E + vongole CIP-0002 + referia CIP-0028; inventory locked; ≤ 4 weeks after Accept.

### 2026-12-05 (Completed)

Waves 1–3 delivered: vongole CIP-0002 admissions; referia CIP-0028 Closed (PR #101); CIP-001E Closed. Optional stable publish and gate tempering remain on CIP-0007 Phase 5.

### 2026-12-05 (trail task)

Publish + `lynguine[assess]` pin tracked separately as `2026-12-05_cip0007-publish-vongole-enable-assess-extra` (Ready).

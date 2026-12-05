---
id: "2026-12-05_cip0007-end-state-sole-restricted-mode"
title: "CIP-0007 Phase 5: End state (2) — sole restricted mode and stable admission API"
status: "Proposed"
priority: "Medium"
created: "2026-12-05"
last_updated: "2026-12-05"
category: "infrastructure"
related_cips: ["0007"]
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

- [ ] referia YAML-callable surface ≡ vongole registry ∪ lynguine access compute
- [ ] Unrestricted / parallel referia admission removed
- [ ] Restricted mode is default then sole (with migration notes)
- [ ] vongole 1.0 (or agreed stable) released with documented admission API
- [ ] Retired aliases (`liquid`, `addsupervisor`, …) gone from YAML compute
- [ ] CIP-0007 implementation checklist Phase 5 complete; CIP ready for Closed after validation

## Related

- CIP: 0007 Phase 5
- Design: `cip/cip0007/verification.md`

## Progress Updates

### 2026-12-05

Task created when breaking CIP-0007 into backlog. Deferred until Phase 4 complete.

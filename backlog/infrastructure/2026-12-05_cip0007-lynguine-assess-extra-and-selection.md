---
id: "2026-12-05_cip0007-lynguine-assess-extra-and-selection"
title: "CIP-0007 Phase 3: lynguine[assess] extra, explicit compute selection, restricted available"
status: "Proposed"
priority: "High"
created: "2026-12-05"
last_updated: "2026-12-05"
category: "infrastructure"
related_cips: ["0007"]
owner: "lawrennd"
dependencies:
- "2026-12-05_cip0007-bootstrap-vongole-repo"
- "2026-12-05_cip0007-phase1-lynguine-compute-prep"
- "2026-12-05_cip0007-vongole-restricted-harness"
tags:
- backlog
- infrastructure
- vongole
- cip0007
- phase3
---

# Task: Phase 3 — extras, selection, restricted available

> CIP-0007 Phase 3. Opt-in vongole for apps; no implicit import fallback; restricted mode available but not sole.

## Description

Ship `lynguine[assess]` (installs vongole), wire explicit compute selection via DI + interface profile, and expose restricted mode as a selectable profile. Missing or not-installed components raise clear errors naming the extra/profile.

## Acceptance Criteria

- [ ] `pip install lynguine[assess]` pulls vongole for a documented lynguine range
- [ ] Interface/profile selects compute engine explicitly (no try-import vongole fallback)
- [ ] Unregistered / wrong-profile function names fail with actionable errors
- [ ] Restricted profile available in parallel with unrestricted
- [ ] Access-only lynguine install unchanged (tests without vongole still pass)

## Related

- CIP: 0007 Phase 3

## Progress Updates

### 2026-12-05

Task created when breaking CIP-0007 into backlog. Status Proposed until Phase 2a–2d land.

---
id: "2026-12-05_cip0007-seed-migrate-referia-assessment"
title: "CIP-0007 Phase 2c: Seed-migrate referia assessment compute into vongole"
status: "Completed"
priority: "High"
created: "2026-12-05"
last_updated: "2026-12-05"
category: "infrastructure"
related_cips: ["0007"]
owner: "lawrennd"
dependencies:
- "2026-12-05_cip0007-register-component-admission-api"
- "2026-10-18_inventory-referia-compute-for-vongole"
tags:
- backlog
- infrastructure
- vongole
- cip0007
- phase2
- seed
---

# Task: Seed-migrate assessment compute into vongole

> CIP-0007 Phase 2c. Move **vongole-bucket** names from the seed inventory; leave referia-(1) in referia.

## Description

Using `cip/cip0007/seed-inventory.md`, admit each vongole-seed function as a free function with declared inputs, L0 + L1 evidence, and the correct effect class / optional extra. Re-express any `self._…` / lambda registrations before admission. Update referia to inherit `vongole.Compute` and drop relocated registrations (review-domain stays temporarily).

## Acceptance Criteria

- [ ] Every inventory row marked **vongole** is either admitted or explicitly deferred with reason
- [ ] No seed uses bound methods or `context=True`
- [ ] Aliases marked retire (`liquid`, `addsupervisor`, …) get deprecation path or are omitted with notes
- [ ] referia inherits vongole and no longer double-registers migrated names
- [ ] Existing referia/DODS tests that use seed names still pass (or have tracked follow-ups)
- [ ] Per-family extras declared where needed (`nlp`, `llm`, `distance`, `viz`)

## Implementation Notes

- Prefer batching by family (numeric, text, LLM, distance, grain/VQ) in sub-commits
- Open inventory questions (grain/VQ, pipeline chrome, `get_url_file`) must be resolved before those rows move
- `ppca_coverage_walk` only after it lands on referia main

## Related

- CIP: 0007 Phase 2 / Phase 4 start
- Inventory: `cip/cip0007/seed-inventory.md`

## Progress Updates

### 2026-12-05

Task created when breaking CIP-0007 into backlog.

### 2026-12-05 (vongole CIP-0001)

Completed in `lawrennd/vongole` `0.1.0a2` (commit on vongole main). Cross-track with vongole CIP-0001 backlog.

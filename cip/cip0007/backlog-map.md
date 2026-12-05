---
created: "2026-12-05"
last_updated: "2026-12-05"  # CIP-0007 Implemented; trailing publish task open
related_cips: ["0007"]
---

# CIP-0007 backlog map

| Phase | Task ID | Status | Notes |
|-------|---------|--------|-------|
| 0 | `2026-10-18_inventory-referia-compute-for-vongole` | Completed | `seed-inventory.md` signed off |
| 0 | `2026-12-05_vongole-verification-tempering-sketch` | Completed | `verification.md` signed off |
| 0 | `2026-12-05_restricted-referia-mode-definition` | Completed | `restricted-referia.md` signed off |
| 0 | `2026-10-18_align-compute-framework-docs-vongole-intent` | Completed | `compute_framework.md` + cross-links |
| 1 | `2026-12-05_cip0007-phase1-lynguine-compute-prep` | Completed | DI, deps, tests; CIP-0011 Closed |
| 2a | `2026-12-05_cip0007-bootstrap-vongole-repo` | Completed | Skeleton (`0.1.0a1`) |
| 2b | `2026-12-05_cip0007-register-component-admission-api` | Completed | Landed in vongole `0.1.0a2` / CIP-0001 |
| 2c | `2026-12-05_cip0007-seed-migrate-referia-assessment` | Completed | First pure batch; extras deferred |
| 2d | `2026-12-05_cip0007-vongole-restricted-harness` | Completed | `vongole.harness` (no referia) |
| 3 | `2026-12-05_cip0007-lynguine-assess-extra-and-selection` | Completed | Extras + selection + restricted available |
| 4a | `2026-12-05_cip0007-referia-inherit-vongole` | Completed | Intermediate (1); bound-method exceptions listed |
| 4b | `2026-12-05_cip0007-downstream-docs-dods` | Completed | Docs + DODS narrative |
| 5 | `2026-12-05_cip0007-end-state-sole-restricted-mode` | Completed | Sole restricted via CIP-001E / vongole-0002 / referia-0028 |
| trail | `2026-12-05_cip0007-publish-vongole-enable-assess-extra` | Completed | vongole 0.1.0a3 on PyPI; `lynguine[assess]` pin live |

**Prerequisite (separate CIP):** CIP-0011 (honest three-phase compute) — **Closed** 2026-12-05. Phase 1 DI assumes thin access finalize + assess `run_pipeline`.

**vongole CIP-0001 / CIP-0002**: Closed. Trailing CIP-0007 work is optional publish/docs/gates (see trail task).

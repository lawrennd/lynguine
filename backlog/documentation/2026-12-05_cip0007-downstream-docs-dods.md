---
id: "2026-12-05_cip0007-downstream-docs-dods"
title: "CIP-0007 Phase 4b: Document live vs target stack, evidence model, DODS composition"
status: "Completed"
priority: "Medium"
created: "2026-12-05"
last_updated: "2026-12-05"
category: "documentation"
related_cips: ["0007"]
owner: "lawrennd"
dependencies:
- "2026-10-18_align-compute-framework-docs-vongole-intent"
- "2026-12-05_cip0007-referia-inherit-vongole"
tags:
- backlog
- documentation
- vongole
- cip0007
- phase4
- dods
---

# Task: Downstream / DODS documentation for vongole

> CIP-0007 Phase 4b. Formalise the story for humans composing stages.

## Description

Update lynguine (and referia/DODS as needed) docs so live vs target inheritance, admission/evidence model, restricted mode, and DODS-style composition of registered components are explicit. Supersedes the thinner 2026-10-18 intent-alignment task once that lands; this task is the post-inherit narrative.

## Acceptance Criteria

- [x] `docs/compute_framework.md` (or successor) states live vs target, evidence ladder summary, and how to call admitted names from YAML
- [x] DODS docs (or linked note) describe stages calling vongole-registered compute with lynguine stores
- [x] lamd (if applicable) mentioned or explicitly N/A
- [x] Cross-links to `cip/cip0007/verification.md` and seed inventory

## Related

- CIP: 0007 Phase 4
- Prior: `2026-10-18_align-compute-framework-docs-vongole-intent`

## Progress Updates

### 2026-12-05

Task created when breaking CIP-0007 into backlog.

### 2026-12-05 (completed)

Updated `docs/compute_framework.md` for live Phase 4 inheritance, YAML/DODS
composition of admitted names, restricted-profile note, and lamd = N/A.
Referia `docs/inheritance.rst` and numeric scoring example README updated.

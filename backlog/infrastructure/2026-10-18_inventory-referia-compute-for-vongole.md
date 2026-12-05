---
id: "2026-10-18_inventory-referia-compute-for-vongole"
title: "Inventory referia compute functions for vongole migration"
status: "Completed"
priority: "High"
created: "2026-10-18"
last_updated: "2026-12-05"
category: "infrastructure"
related_cips: ["0007"]
owner: "lawrennd"
dependencies: []
tags:
- backlog
- infrastructure
- vongole
- compute
- inventory
---

# Task: Inventory referia compute for vongole

> Phase 0 inventory for CIP-0007.

## Description

Produce a definitive table of every name in `referia.assess.compute.Compute._compute_functions_list` (including LLM extras) classified into lynguine / vongole / referia-(1) / retire-alias buckets.

## Acceptance Criteria

- [x] Table covers every registered compute `name` in referia (non-LLM and LLM) — 97 names checked 2026-12-05
- [x] Each row has: name, proposed bucket, notes (module path implied by referia/lynguine registries)
- [x] Explicit row group for LLM: generic → vongole; review-domain → referia-(1)
- [x] Table in `cip/cip0007/seed-inventory.md`; linked from CIP-0007 Related Work
- [x] No code moved as part of this task

## Related

- CIP: 0007 Phase 0
- Spec: [`cip/cip0007/seed-inventory.md`](../../cip/cip0007/seed-inventory.md)

## Progress Updates

### 2026-10-18

Task created with CIP-0007 revision.

### 2026-12-05

Draft inventory written; In Progress for review.

### 2026-12-05 (complete)

Signed off inventory: completeness vs referia `main`, classification decisions closed (grain fitters → vongole; pipeline chrome → vongole initially; converters / `get_url_file` / `file*_from_re` / `pdf_extract_text` → lynguine access rebucket; `run_*` → referia-(1)). Task → Completed.

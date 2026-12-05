---
id: "2026-10-18_align-compute-framework-docs-vongole-intent"
title: "Align compute docs and CIP cross-links with vongole intent"
status: "Completed"
priority: "High"
created: "2026-10-18"
last_updated: "2026-12-05"
category: "documentation"
related_cips: ["0007"]
owner: "lawrennd"
dependencies: []
tags:
- backlog
- documentation
- vongole
- compute
---

# Task: Align compute docs with vongole intent

> Documentation / CIP cleanup for CIP-0007 Accepted story (registry + tempering + restricted mode).

## Description

Update lynguine documentation and related CIP/requirement pointers so intended vs live stacks are explicit.

## Acceptance Criteria

- [x] `docs/compute_framework.md` states intended vs live inheritance; lists lynguine access registry; marks assessment as referia-today / vongole-target; does not over-claim honest `precompute`/`postcompute` (points at CIP-0011)
- [x] LLM placement matches CIP-0004 → vongole (docs do not claim LLM in lynguine)
- [x] CIP-0011 References link CIP-0007 as consumer of honest phases
- [x] CIP-0013 supersession of vongole `files.py` still matches CIP-0007 (unchanged)
- [x] REQ-0006 progress note references 2026-12-05 Phase 0 sign-off
- [x] CIP-0007 Related Work / design notes cover inventory, verification, restricted mode

## Related

- CIP: 0007, 0004, 0011, 0013
- REQ: 0006

## Progress Updates

### 2026-10-18

Task created.

### 2026-12-05

Marked Ready after CIP-0007 Accept.

### 2026-12-05 (complete)

Updated `docs/compute_framework.md` (live/target, access name list, restricted pointer, CIP-0011 honesty note). CIP-0011 References and REQ-0006 progress updated. Task → Completed.

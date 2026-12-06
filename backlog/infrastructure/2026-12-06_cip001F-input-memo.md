---
id: "2026-12-06_cip001F-input-memo"
title: "CIP-001F Phase 3: input-hash memoisation + docs"
status: "Ready"
priority: "High"
created: "2026-12-06"
last_updated: "2026-12-06"
category: "infrastructure"
related_cips: ["001F"]
owner: "Neil D. Lawrence"
dependencies:
- "2026-12-06_cip001F-named-multi-output"
- "2026-12-06_cip001F-arg-coercion-hook"
tags:
- backlog
- compute
- memoisation
- cip001F
---

# Task: CIP-001F Phase 3 — input-hash memoisation + docs

## Description

Opt-in skip when declared inputs are unchanged since the last successful
write for this index/entry. Session **object-local** memo storage only
(Accept 2026-12-06). Document interaction with `refresh` and update
`docs/compute_framework.md`.

## Acceptance Criteria

- [ ] YAML opt-in: `skip_if_inputs_unchanged: true` (synonym `memo: inputs`)
- [ ] Digest covers declared inputs after prep/coercion + function identity stamp
- [ ] Unchanged inputs + present outputs → skip; input change → recompute
- [ ] `refresh: true` forces recompute; missing outputs always compute
- [ ] Memo is object-local to the assess session (no user-schema column in v1)
- [ ] Unit tests for skip / change / refresh force
- [ ] `docs/compute_framework.md` + brief release note for Mapping returns + memo

## Implementation Notes

- Distinct from emptiness-based `refresh: false`
- vongole CIP-0005 Phase 4 deprecates `force_refit` after this lands — not
  this task’s scope

## Related

- CIP: 001F
- Unblocks: vongole CIP-0005 Phase 4

## Progress Updates

### 2026-12-06

Task created (Ready) on CIP-001F Accept.

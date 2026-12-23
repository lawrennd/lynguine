---
id: "2026-12-23_cip0034-parallel-safe-policy"
title: "Set plan.parallel_safe from vongole effect; lock candidate recording"
status: "Ready"
priority: "High"
created: "2026-12-23"
last_updated: "2026-12-23"
category: "features"
related_cips: ["0034"]
owner: "Neil D. Lawrence"
dependencies:
- "2026-12-23_cip0034-compute-plan-call-apply"
tags:
- backlog
- compute
- concurrency
- vongole
---

# Task: Set `plan.parallel_safe` from vongole `effect`

> Implements CIP-0034 *Pooling policy*.

## Description

Add `POOLABLE_EFFECTS = frozenset({"external", "read-io"})` and set
`plan.parallel_safe` from three conditions: no compute context, no
`function_args`, and an `effect` in `POOLABLE_EFFECTS`. Guard
`Compute._candidates_used` with a lock so pooled calls under the `development`
profile record candidates safely.

## Acceptance Criteria

- [ ] `parallel_safe` is true for `external` and `read-io` entries only.
- [ ] `parallel_safe` is false for `pure`, `pure-seeded`, `state-passing`, an
      undeclared effect, `context: true`, and entries with `function_args`.
- [ ] An entry dict with no `effect` key plans as serial (older vongole,
      lynguine access functions).
- [ ] The decision table from CIP-0034 is reproduced in the
      `POOLABLE_EFFECTS` docstring, with the date of the decision.
- [ ] A test submits 16 plans with varying sleep durations to a
      `ThreadPoolExecutor(max_workers=4)`; `apply` in index order writes the
      same values as a serial `run`, and workers never receive `data`.
- [ ] A test under `compute_profile="development"` shows `candidates_used()`
      is complete and duplicate-free after concurrent calls.

## Implementation Notes

- Depends on the vongole task that emits `effect` on registry entries
  (`2026-12-23_cip0034-vongole-emit-effect`). Until it lands, tests use
  hand-built registry entries with an `effect` key.
- Run `poetry run pytest` before committing.

## Related

- CIP: 0034
- Vongole tasks: `2026-12-23_cip0034-vongole-emit-effect`

## Progress Updates

### 2026-12-23
Task created with Ready status when CIP-0034 was accepted.

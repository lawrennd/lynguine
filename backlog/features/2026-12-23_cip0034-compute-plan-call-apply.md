---
id: "2026-12-23_cip0034-compute-plan-call-apply"
title: "Split Compute.run into plan, call and apply"
status: "Ready"
priority: "High"
created: "2026-12-23"
last_updated: "2026-12-23"
category: "features"
related_cips: ["0034"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- compute
- concurrency
---

# Task: Split `Compute.run` into `plan`, `call` and `apply`

> Implements the seam described in CIP-0034 (Detailed Description, phases 1 to 3).

## Description

Add `ComputePlan` and `ComputeOutcome` to `lynguine/assess/compute.py`, add
`Compute.plan`, `Compute.call` and `Compute.apply`, and rewrite `Compute.run`
as `plan → call → apply` per entry. Behaviour of `run`, `prep`, `gca_`,
`gcf_`, `preprocess`, `run_pipeline` and `run_all` must not change.

## Acceptance Criteria

- [ ] `ComputePlan` and `ComputeOutcome` exist as frozen dataclasses.
- [ ] `plan` returns `None` for soft-fill skips and input-memo hits, and
      otherwise returns resolved, coerced kwargs.
- [ ] `plan` converts a `prep` or `resolve_kwargs` failure into
      `pre_error` under `on_error: empty` and re-raises under `raise`.
- [ ] `call` never receives `data`, passes `self` only for `context: true`
      entries, and keeps the `development` candidate scope.
- [ ] `apply` re-raises under `on_error: raise`; under `empty` it records the
      notice and writes `{}` (or a tuple of `{}` for multi-output).
- [ ] `apply` focuses `plan.index` before writing.
- [ ] Every existing compute, memo, coercion, `on_error` and vongole-profile
      test passes unchanged.
- [ ] New equivalence tests: `run` equals manual `plan → call → apply` for
      skip, refresh, multi-output (Mapping, dataclass, tuple, `"_"`),
      append and prepend, immutable columns, `arg_types`, memo hit and miss,
      and both `on_error: empty` failure points.

## Implementation Notes

- Keep `gcf_` and `compute_function.resolve_kwargs` intact.
- `parallel_safe` is set to `False` here; the pooling rule lands in the
  sibling task `2026-12-23_cip0034-parallel-safe-policy`.
- Run `poetry run pytest` before committing.

## Related

- CIP: 0034
- Consumer: referia CIP-002B

## Progress Updates

### 2026-12-23
Task created with Ready status when CIP-0034 was accepted.

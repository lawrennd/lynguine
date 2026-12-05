---
id: "2026-12-05_cip0011-contract-tests"
title: "CIP-0011: Contract tests for three-phase compute dispatch"
status: "Ready"
priority: "High"
created: "2026-12-05"
last_updated: "2026-12-05"
category: "infrastructure"
related_cips: ["0011"]
owner: "lawrennd"
dependencies: []
tags:
- backlog
- infrastructure
- cip0011
- compute
- phases
---

# Task: Contract tests for phase dispatch

> CIP-0011 step 2 — tests first, before engine wiring.

## Description

Add behavioural tests that lock the Accepted contract (decisions 1B + 2A):

- Top-level `precompute` → `compute` → `postcompute` run **in order** via the pipeline API (once wired; until then tests may be `xfail`/`pytest.mark` gated on the orchestrator landing in the next task — prefer writing asserts against the intended API and implementing to green).
- `column_args` in `postcompute` sees values written by `compute`.
- Access nested `compute:` that requests `postcompute` / `column_args` / `subseries_args` **errors clearly** (decision 2A).
- Thin access `finalize_data` still succeeds for per-row Series-only nested `compute`.

Do not rely on mocks of `run` alone — assert observable field writes and call order.

## Acceptance Criteria

- [ ] Tests cover phase order for stored `_computes` lists
- [ ] Tests cover `column_args` writeback on the focused row after compute
- [ ] Tests cover access finalize reject of assess-only features
- [ ] Tests cover thin per-row access compute still works
- [ ] CI fails if `postcompute` is silently ignored once the engine task lands

## Implementation Notes

- Prefer tests under `tests/` next to existing compute / io suites
- Name the pipeline API as decided in the engine task (`run_pipeline` or final name); keep tests DRY against that name
- Negative cases: document that mocking `run` is insufficient

## Related

- CIP: 0011
- Unblocks: `2026-12-05_cip0011-engine-phase-orchestration`

## Progress Updates

### 2026-12-05

Task created on CIP-0011 backlog breakdown.

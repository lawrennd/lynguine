---
id: "2026-12-06_cip001F-arg-coercion-hook"
title: "CIP-001F Phase 2: Spec / YAML argument coercion hook"
status: "Completed"
priority: "High"
created: "2026-12-06"
last_updated: "2026-12-06"
category: "infrastructure"
related_cips: ["001F"]
owner: "Neil D. Lawrence"
dependencies:
- "2026-12-06_cip001F-named-multi-output"
tags:
- backlog
- compute
- coercion
- cip001F
---

# Task: CIP-001F Phase 2 — Spec / YAML argument coercion hook

## Description

After prep resolves arguments and before the function call, coerce values
using a subclass hook `resolve_arg_types(fname) -> Mapping[str, str] | None`
plus optional YAML `arg_types:` override. Plain `lynguine.Compute` returns
`None` (no new coercion). Do not import vongole at lynguine module level.

## Acceptance Criteria

- [x] Hook protocol documented and implemented on `Compute`
- [x] YAML `arg_types:` overrides hook when both present
- [x] Coerce `int` / `float` / `bool` / `str` / `matrix`|`array` per CIP table
- [x] Unknown declared type → error; already-correct types pass through
- [x] Unit tests with a fake Spec / stub subclass; hook `None` ⇒ no coercion
- [x] lynguine stays importable without vongole

## Implementation Notes

- Accept chose option **C** (hook A + YAML override)
- vongole’s interim coerce-in-`vongole.Compute` can be deleted after this
  lands (tracked in vongole CIP-0005 Phase 3, not this task’s Close)
- Helpers: `_coerce_compute_arg`, `_coerce_compute_kwargs`, `_merge_arg_types`
- `mapping` / `sequence` require already-structured values (no JSON parse)

## Related

- CIP: 001F
- Depends on: Phase 1 named multi-output (recommended order)

## Progress Updates

### 2026-12-06

Task created (Ready) on CIP-001F Accept.

### 2026-12-06 (later)

Implemented on `cip001F-coercion-hook`: hook + YAML override wired in
`gcf_` before the callee runs; contract tests in
`test_cip001F_arg_coercion.py`. Status → Completed.

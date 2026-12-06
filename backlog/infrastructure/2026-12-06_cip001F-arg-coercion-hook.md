---
id: "2026-12-06_cip001F-arg-coercion-hook"
title: "CIP-001F Phase 2: Spec / YAML argument coercion hook"
status: "Ready"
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

- [ ] Hook protocol documented and implemented on `Compute`
- [ ] YAML `arg_types:` overrides hook when both present
- [ ] Coerce `int` / `float` / `bool` / `str` / `matrix`|`array` per CIP table
- [ ] Unknown declared type → error; already-correct types pass through
- [ ] Unit tests with a fake Spec / stub subclass; hook `None` ⇒ no coercion
- [ ] lynguine stays importable without vongole

## Implementation Notes

- Accept chose option **C** (hook A + YAML override)
- vongole’s interim coerce-in-`vongole.Compute` can be deleted after this
  lands (tracked in vongole CIP-0005 Phase 3, not this task’s Close)

## Related

- CIP: 001F
- Depends on: Phase 1 named multi-output (recommended order)

## Progress Updates

### 2026-12-06

Task created (Ready) on CIP-001F Accept.

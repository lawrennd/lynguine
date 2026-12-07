---
author: "Neil D. Lawrence"
created: "2026-12-06"
id: "001F"
last_updated: "2026-12-07"
status: "Closed"
compressed: true
related_requirements: ["0002", "0005", "0006"]
related_cips: ["0007", "0011"]
tags:
- cip
- assess
- compute
- multi-output
- memoisation
- coercion
- vongole
title: "Compute call contract: named multi-output, input memoisation, Spec-driven coercion"
---

# CIP-001F: Compute call contract — named multi-output, input memoisation, Spec-driven coercion

> **Cross-repo note**: Consumed by vongole
> [CIP-0005](https://github.com/lawrennd/vongole/blob/main/cip/cip0005.md)
> Phases 3–4. CIP-0011 Closed three-phase *dispatch*; this CIP is the call
> *contract* inside a single phase (how arguments arrive, how returns are
> written, when the call is skipped). Do not reopen CIP-0011 for these
> features.

## Status

- [x] Proposed - Initial idea documented
- [x] Accepted - Approved, ready to start work
- [x] In Progress - Actively being implemented
- [x] Implemented - Work complete, awaiting verification
- [x] Closed - Verified and complete
- [ ] Rejected - Will not be implemented (add reason, use superseded_by if replaced)
- [ ] Deferred - Postponed (use blocked_by field to indicate blocker)

## Summary

Today `lynguine.assess.compute.Compute.run` unpacks multi-field returns
**by position** (tuple ↔ `field: [a, b, …]`), skips work only when output
columns are already non-missing (`refresh: false`), and leaves YAML/store
string values to each callee to coerce. That pushes engine concerns into
every assessment function (long positional tuples, `force_refit`,
`_coerce_*` / `_as_*` helpers).

This CIP adds three related capabilities to the assess compute call path:

1. **Named multi-output** — Mapping / dataclass returns assign to columns by
   **name**; tuples keep positional behaviour.
2. **Input-hash memoisation** — Optional skip when declared inputs are
   unchanged since the last successful write (distinct from emptiness-based
   `refresh`).
3. **Spec-driven argument coercion** — Before calling an admitted component
   (or any compute entry that declares input types), coerce stored values to
   declared types so callees see ints/bools/matrices, not raw YAML strings.

**Which requirements?** REQ-0002 (runtime matches documented contract),
REQ-0005 (config options that actually work), REQ-0006 (engine concerns stay
in lynguine; vongole admits assessors). Aligns with tenet “explicit
infrastructure” and CIP-0007’s “inherit the engine; admit the assessors”.

## Motivation

vongole CIP-0005 decomposes grain MPPCA into a pure model core and
state-passing catalogue transitions. Phases 1–2 keep today’s YAML surface
(positional tuples, `force_refit`, per-module coercion). Phases 3–4 delete
that surface **only if** lynguine provides the engine contract below.

Without this CIP:

- Specs cannot graduate from `outputs="tuple"` to typed field maps.
- Every grain/VQ function re-implements skip-if-unchanged and string coercion.
- vongole.Compute would grow interim forks that violate “extend lynguine,
  don’t fork it”.

CIP-0011 restored honest `precompute` / `compute` / `postcompute` ordering.
It deliberately did **not** change how a single entry’s args and returns are
handled. That gap is this CIP.

### What exists today (as-is)

| Concern | Current behaviour |
|---------|-------------------|
| Multi-output | `field: [a, b, …]` requires a **tuple** return; values zip to columns by **index** (`compute.py` ~401–495) |
| Skip | `refresh: false` skips when every output column is already non-missing; append/prepend always run |
| Coercion | Callers / callees; `_set_value_with_coercion` only on **write** dtype repair in `data.py` |

Grain’s `force_refit` + “R rows match embeddings” is **not** the same as
emptiness skip: outputs may be present but stale relative to inputs.

## Detailed Description

### Capability 1 — Named multi-output

**Rule:** When `field` is a list (or an explicit mapping of names):

- If the function returns a `Mapping` (dict) or a dataclass / named tuple with
  fields, assign `result[name] → column` for each configured field name.
  Missing keys → clear error listing expected vs provided names.
- If the function returns a `tuple` / `list`, keep **positional** zip (today’s
  behaviour) so existing YAML keeps working.
- Single-field entries unchanged (`field: one` ↔ scalar return).

**Config sketch (non-normative):**

```yaml
compute:
  - function: subject_grain_seed_fit
    field:
      - responsibilities
      - topic_keys
      - topic_labels
      # …
```

After vongole adapters return records:

```python
return {
    "responsibilities": cat.responsibilities,
    "topic_keys": list(cat.keys),
    ...
}
```

Optional later: `field: {responsibilities: R, topic_keys: keys}` for rename
maps — out of scope unless Accept opts in; default is identity name match.

**Falsifier:** A Mapping return with keys that do not cover `field` fails
loudly; a tuple return of the wrong length still fails as today.

### Capability 2 — Input-hash memoisation

**Rule:** When an entry opts in (proposed key `memo: inputs` or
`skip_if_inputs_unchanged: true` — final name on Accept), compute a stable
digest of the **declared input arguments** (after prep/coercion) plus a
version stamp for the function identity. If the digest equals the digest
stored alongside the last successful write for this index/entry, **skip**
the call (leave outputs untouched), unless `refresh: true` or an explicit
invalidate flag is set.

**Distinct from `refresh`:**

| Mechanism | Question |
|-----------|----------|
| `refresh: false` | Are outputs already non-missing? |
| Input memo | Are **inputs** unchanged since last write? |

Both may apply: missing outputs always compute; present outputs may still
recompute when inputs changed; present outputs + unchanged inputs skip.

**Storage:** Prefer a side channel that does not pollute user schemas — e.g.
compute-private metadata on the DataFrame object, or a reserved
`_lynguine_memo` column map keyed by `(function, field-tuple)`. Accept must
pick one; provisional preference is **in-memory / object-local memo** for the
lifetime of the assess session, with optional persistence deferred.

**Grain implication:** `force_refit` becomes redundant once memo lands;
vongole CIP-0005 Phase 4 deprecates it after one alpha of ignore-compat.

### Capability 3 — Spec-driven argument coercion

**Rule:** After `prep` resolves arguments and before the function call, if the
callable is associated with a type map (vongole `Spec.inputs`, or an optional
YAML `arg_types:` block for non-vongole entries), coerce each value:

| Declared type | Coercion |
|---------------|----------|
| `int` / `float` / `bool` | From str / numeric; reject empty / garbage |
| `str` | `str(value)` if not None |
| `matrix` / `array` | `np.asarray`; object columns of lists stacked as today in grain helpers |
| `mapping` / `sequence` | parse JSON-ish only if Accept allows; else require already-structured |

Unknown declared types → error. Values already of the right type pass through.

**Who owns the Spec?** vongole registry is the source for admitted names.
lynguine must not import vongole at module level. Options for Accept:

- **A (preferred):** `Compute` subclass hook / protocol —
  `resolve_arg_types(fname) -> Mapping[str, str] | None`. `vongole.Compute`
  implements it from the registry; plain `lynguine.Compute` returns None
  (no coercion beyond today’s behaviour).
- **B:** Optional `arg_types` on the YAML entry only (no registry).
- **C:** Both — YAML overrides registry when both present.

Provisional: **A + optional YAML override (C)**.

Interim: vongole may coerce inside `vongole.Compute` until this CIP Closes;
that override is marked for deletion when lynguine lands the hook.

### Explicit non-goals

- Changing three-phase orchestration (CIP-0011)
- Wide flatten / series reshape (CIP-0010 / related)
- Formal L2 evidence for lynguine itself
- Requiring every compute entry to use named outputs (tuples remain valid)
- Persisted cross-process memo stores (session-local first)

### One CIP vs three

Filed as **one** CIP because the three capabilities share the call path and
vongole CIP-0005 references a single engine contract. On Accept we may split
into 001F / 0020 / 0021 if sequencing or ownership demands it; the default is
to keep one document with three implementation phases.

## Implementation Plan

1. **Contract tests first** — named Mapping assign; tuple still positional;
   memo skip / refresh interaction; coercion via hook with fake Spec.
2. **Named multi-output** in `Compute.run` (and any shared helper used by
   `run_pipeline`).
3. **Arg-type hook + coercion** (Capability 3) — unblocks deleting `_coerce_*`
   in vongole even before memo.
4. **Input memo** (Capability 2) — opt-in key; document interaction with
   `refresh`.
5. **Docs** — `docs/compute_framework.md`; release note for Mapping returns.
6. **vongole follow-through** — CIP-0005 Phases 3–4 (separate repo); not
   Close criteria for this CIP, but smoke link in testing.

## Backward Compatibility

- Tuple multi-output: **unchanged**.
- Mapping returns that previously errored (“not a tuple”) become valid when
  `field` is a list — behaviour change only for callables that already
  returned dicts (rare; treat as bugfix toward the new contract).
- New YAML keys (`memo`, `arg_types`) default off.
- Coercion may surface latent bad store values that stringly-typed callees
  previously swallowed — prefer loud errors.

## Testing Strategy

- Unit: Mapping → columns by name; missing key error; extra keys ignored or
  error (Accept decision).
- Unit: tuple path regression (existing multi-field goldens).
- Unit: memo — second call skipped; input change recomputes; `refresh: true`
  forces.
- Unit: coercion int/bool/float from strings; reject invalid; hook None ⇒ no
  coercion.
- Integration: vongole grain seed adapter returning a record (after Phase 3)
  writes expected columns under restricted profile.

## Related Requirements

- [REQ-0002](../requirements/req0002_predictable-architecture.md)
- [REQ-0005](../requirements/req0005_config-flexibility.md)
- [REQ-0006](../requirements/req0006_clear-architectural-boundaries.md)

## Implementation Status

- [x] Accept decisions (memo storage; arg_types vs hook; extra Mapping keys) — 2026-12-06
- [x] Contract tests (Phase 1 Mapping / tuple / missing-key) — 2026-12-06
- [x] Named multi-output — 2026-12-06
- [x] Spec / YAML coercion hook — 2026-12-06
- [x] Input-hash memoisation — 2026-12-06
- [x] Docs + release notes — 2026-12-06

## Notes

**2026-12-06 (Proposed)**: Drafted so vongole CIP-0005 Phase 1–2 can proceed
against a written engine contract. Raise Accept before vongole Phase 2 closes
so Phase 3 is not blocked on design thrash.

**2026-12-06 (Implemented)**: All three capabilities landed — named
multi-output, Spec/YAML coercion hook, session-local input-hash memo.
Docs updated in `docs/compute_framework.md`. Awaiting validation before Close.

**2026-12-06 (Closed)**: Validated via merged PRs #92 / #93-or-#94 / #94.
`compressed: false` — formal-doc compression deferred until asked.

**2026-12-06 (Accepted)** — locked decisions:

1. **Memo storage**: session **object-local** first (lifetime of the assess
   `Compute` / DataFrame session). No reserved user-schema column in v1;
   optional persistence is a follow-on, not this CIP’s Close bar.
2. **Mapping returns with *extra* keys**: **ignore** extras; **error** only
   when a configured `field` name is missing from the Mapping.
3. **Capability order**: named multi-output → Spec/YAML coercion hook →
   input-hash memo (as recommended). YAML opt-in key for memo:
   `skip_if_inputs_unchanged: true` (alias `memo: inputs` accepted as
   synonym in parser if both appear).
4. **Arg types**: hook protocol **A** + optional YAML `arg_types:` override
   (**C**). `vongole.Compute.resolve_arg_types` reads the registry; plain
   lynguine returns `None`.

## References

- vongole [CIP-0005](https://github.com/lawrennd/vongole/blob/main/cip/cip0005.md) — grain decompose; Phases 3–4 consume this CIP
- [CIP-0011](./cip0011.md) — three-phase dispatch (Closed; complementary)
- [CIP-0007](./cip0007.md) — lynguine / vongole split
- `lynguine/assess/compute.py` — positional multi-output (~401–495), `refresh` skip
- `lynguine/assess/data.py` — `_set_value_with_coercion` (write path only)

**2026-12-07 (Compressed):** Distilled into `docs/compute_framework.md` — Named multi-output, arg_types, input memo. `compressed: true`.

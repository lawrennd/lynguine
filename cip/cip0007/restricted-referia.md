---
created: "2026-12-05"
last_updated: "2026-12-05"
related_cips: ["0007"]
related_backlog: ["2026-12-05_restricted-referia-mode-definition"]
status: signed-off
---

# Restricted referia / restricted compute profile

Phase 0 definition for CIP-0007. Spec only — no production default flip in this note.

## Intent

**Restricted mode** is a compute profile in which YAML-callable assessment names resolve only from:

1. **lynguine access compute** (engine registry: templates, timestamps, CIP-0013 document→units helpers, and any access-rebucketed converters), and  
2. **vongole-admitted** assessment components (identity + spec + evidence at the profile’s minimum level).

It is:

- the **verification harness** environment (lives in vongole; plain lynguine frames / fixture stores; **no referia dependency**), and  
- the **eventual sole mode** for assessment YAML callables in apps (CIP-0007 Phase 5 / end state (2)).

## Naming

| Name | Use |
|------|-----|
| `restricted` | Canonical profile id for interface / DI selection |
| “restricted referia” | App-facing phrase when referia runs with this profile |
| `science` / `dods` (optional later) | Stricter minimum evidence + required spec sign-off (see verification note) |

Interface key (Phase 3 implemented in `lynguine.assess.select`):

```yaml
# interface / flow
compute_profile: restricted   # or unrestricted; omit / access = lynguine engine only
```

Selection is **explicit**. No silent `try: import vongole` fallback (CIP-0007 Phase 3). Install `lynguine[assess]` (or `vongole`) when using `restricted` / `unrestricted`.

## Callable resolution

Under `compute_profile: restricted`:

| Callable source | Allowed? |
|-----------------|----------|
| lynguine access registry | Yes |
| vongole registry (admitted; evidence ≥ profile minimum) | Yes |
| referia-local / unrestricted app registry | **No** |
| Unknown name | **No** — clear error |

Errors must name the profile and, when useful, the missing extra (`vongole[nlp]`, …) or evidence shortfall.

Top-level YAML keys `precompute` / `compute` / `postcompute` are unchanged. Restricted mode constrains **which function names** may appear in those lists, not the phase model itself. Honest phase **dispatch** remains CIP-0011.

## Intermediate vs sole mode

| Stage | Behaviour |
|-------|-----------|
| **Parallel (Phases 3–4)** | `restricted` available alongside `unrestricted` (or equivalent). referia-(1) names may still run only under unrestricted / app-local admission. |
| **Sole (Phase 5)** | Assessment YAML callables ≡ vongole registry ∪ lynguine access. Unrestricted assessment admission removed. Migration notes required. |

This Phase 0 task does **not** flip production defaults.

## Harness invocation

The harness is a vongole responsibility (CIP-0007 Phase 2d / vongole CIP-0001):

```text
lynguine frames + fixture stores
        → vongole.Compute (restricted profile)
        → only access ∪ admitted names
```

Indicative entry points (names finalised in implementation):

- `vongole.harness.run_restricted(interface, data, …)`  
- pytest fixtures that construct `Compute` with `compute_profile="restricted"` and assert unknown names fail closed  
- Evidence recording: component name, spec version, implementation version, evidence level per call (verification note)

Referia is not imported by the harness.

## Relation to verification tempering

Profiles carry a **minimum evidence level** (from `cip/cip0007/verification.md`):

| Profile | Initial minimum | Later tightening |
|---------|-----------------|------------------|
| `restricted` (default) | L1 | L2 |
| science-facing / DODS (optional) | L1 + spec sign-off | L3 → L4 for pure core |

## Sequencing

1. Phase 0: this definition + inventory + verification sketch (**this note**).  
2. Phase 2: vongole admission + restricted harness (no referia).  
3. Phase 3: `lynguine[assess]` + explicit profile selection; restricted available in parallel.  
4. Phase 4: referia inherits vongole; intermediate (1) surface.  
5. Phase 5: restricted becomes sole.

## Sign-off

**2026-12-05**: Definition accepted for CIP-0007 Phase 0. Implementation remains Phase 2d / 3+.

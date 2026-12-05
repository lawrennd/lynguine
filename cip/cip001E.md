---
author: "Neil D. Lawrence"
created: "2026-12-05"
id: "001E"
last_updated: "2026-12-05"
status: "Proposed"
compressed: false
related_requirements: ["0006"]
related_cips: ["0007", "0011", "0013"]
tags:
- cip
- architecture
- vongole
- phase-5
- compute-surface
- cross-repo
title: "CIP-0007 Phase 5 — end-state compute surface (1)→(2)"
---

# CIP-001E: CIP-0007 Phase 5 — end-state compute surface (1)→(2)

> **Cross-repo program CIP.** Implementation HOW for vongole-local admission is [vongole CIP-0002](https://github.com/lawrennd/vongole/blob/main/cip/cip0002.md). Implementation HOW for referia re-expression and sole restricted mode is [referia CIP-0028](https://github.com/lawrennd/referia/blob/main/cip/cip0028.md). This document owns sequencing, the free-function contract, inventory classification rules, and closing lynguine CIP-0007 Phase 5.

## Status

- [x] Proposed - Initial idea documented
- [ ] Accepted - Approved, ready to start work
- [ ] In Progress - Actively being implemented
- [ ] Implemented - Work complete, awaiting verification
- [ ] Closed - Verified and complete
- [ ] Rejected - Will not be implemented
- [ ] Deferred - Postponed

## Summary

Finish CIP-0007 Phase 5 on a **near-term** clock: advance the compute surface from intermediate (1) to end state (2) so that YAML-callable assessment compute is exactly lynguine access ∪ vongole-admitted free functions, and restricted mode is the sole referia profile.

**Which requirements does this CIP address?** REQ-0006 (clear architectural boundaries), via CIP-0007 Phase 5.

## Motivation

Phase 4 shipped the inheritance stack (`lynguine → vongole → referia`) and moved pure seeds into vongole. referia still lists ~18 **bound-method / `data=self`** YAML registry exceptions with a removal target of **2027-06-30** — far too late for a transition that is already mechanically clear.

End state (2) is already decided in CIP-0007. What was missing is a focused program CIP that:

1. Replaces the far calendar date with Accept-relative delivery
2. Defines the free-function contract once (so vongole and referia do not diverge)
3. Classifies every exception before code moves
4. Sequences vongole admission and referia sole-mode flip without reopening CIP-0007’s Phase 0–4 work

## Detailed Description

### End state (reminder)

| Mode | YAML resolves | Parallel referia admission |
|------|---------------|----------------------------|
| Intermediate (1) — **today** | lynguine access + vongole seeds + referia local list (incl. bound exceptions) | Yes (`_compute_functions_list` + `_BOUND_METHOD_REGISTRY_EXCEPTIONS`) |
| End state (2) — **this CIP** | lynguine access ∪ vongole-admitted only | No — empty exception set; default `compute_profile="restricted"` |

### Free-function contract (normative)

A YAML-callable assessment component must be:

1. **A free function or static callable** — not a bound method, not a closure over `Compute` / `self`
2. **Stateless** — no store writes inside the component; lynguine frames/stores supply state via explicit arguments
3. **Explicit context** — anything today’s wrappers pull from `self` (`_interface`, declared store paths, codebook/roster, pipeline manifest, LLM cache dir) becomes a **named parameter** supplied by YAML / flow args / prep — not `default_args: {data: self}`
4. **Admitted only through vongole** for assessment names (lynguine keeps access names such as `render_liquid`)

vongole already rejects context-bound callables at `register_component` (`vongole/registry.py`). This CIP makes that rule the referia YAML surface rule as well.

### Inventory classification (do first)

Every name in referia `_BOUND_METHOD_REGISTRY_EXCEPTIONS` gets exactly one bucket:

| Bucket | Meaning | Destination |
|--------|---------|-------------|
| **A — Access collapse** | Already (or should be) lynguine access compute | Stop dual-registering in referia; configs use the lynguine name |
| **B — Re-admit** | General assessment; free function + L0/L1 evidence | vongole CIP-0002 admission batch |
| **C — Drop from YAML** | Study/orchestrator too contextual for the verified registry | Remain as Python helpers / notebook API; remove from `_compute_functions_list` |

**Initial classification (proposed; confirm on Accept):**

| Name | Bucket | Notes |
|------|--------|-------|
| `liquid` | **A** | lynguine already exposes `render_liquid(compute, template, **kwargs)`; retire referia alias + `data=self` |
| `pipeline_dag_figure` | **B** or **C** | Free fn exists; needs manifest path as arg — prefer **B** if signature is pure |
| `pipeline_stage_params_md` | **B** or **C** | Same as above |
| `named_store_status` | **B** | Free fn already takes `interface` / `data` / `llm_cache_dir` explicitly |
| `run_wordlist_floor` | **B** | Mostly pure once quotes/bases are args |
| `run_question_type_stress` | **B** | Same family |
| `run_format_share_compare` | **B** | Free fn exists; wrappers fill gaps from stores |
| `run_basis_share_compare` | **B** | Same |
| `run_document_distance_analysis` | **B** | Wrapper loads codebook/roster — make paths/args explicit |
| `llm_classify_grounds` | **B** (extras) or **C** | LLM + study payload; vongole `[llm]` if generalisable |
| `run_rebuild_speaker_turns` | **C** (default) | Access/workshop rebuild; YAML optional |
| `run_stories_follow_stories` | **C** (default) | Study-specific |
| `run_analysis_multiverse` | **C** (default) | Orchestrator; Python/DAG driver may call free helpers |
| `run_kind_reconstruction` | **B** or **C** | Science-facing — human method review if **B** |
| `run_basis_reconstruction` | **B** or **C** | Same |
| `run_lens_reconstruction` | **B** or **C** | Same |
| `subject_grain_propose_split` | **C** (default) | Interactive grain UX; not a pure assessment seed |
| `subject_grain_name_focus_topic` | **C** (default) | Same |
| `subject_grain_ensure_seed_names` | **C** (default) | On-load side effect pattern |

Buckets marked “default” may move **C→B** only with an explicit free-function signature and vongole evidence — never by registering `self._…`.

### Delivery clock

| Milestone | Target |
|-----------|--------|
| Accept this CIP + vongole CIP-0002 + referia CIP-0028 | Same review pass |
| Inventory locked (table above final) | ≤ 3 days after Accept |
| Wave 1: bucket **A** + thin **B** registrations | ≤ 1 week after Accept |
| Wave 2: remaining **B**; **C** removed from YAML | ≤ 2 weeks after Accept |
| Wave 3: referia sole restricted + empty exception frozenset | ≤ 3 weeks after Accept |
| CIP-0007 Phase 5 checklist complete; this CIP Closed | ≤ 4 weeks after Accept |

Replace all “no later than 2027-06-30” language with **Wave 3 / ≤ 4 weeks after Accept**.

### Sequencing across repos

```
lynguine CIP-001E (this) ──coordinates──┐
                                        ├──► vongole CIP-0002 (admit B)
                                        └──► referia CIP-0028 (re-express, drop C, sole restricted)
```

1. Lock inventory (this CIP)
2. vongole admits **B** free functions (CIP-0002)
3. referia removes wrappers / dual admission; flips sole restricted (CIP-0028)
4. Update CIP-0007 Phase 5 checkboxes; close this CIP

### Out of scope

- Reopening Phase 0–4 design (inheritance and seed move already shipped)
- Lean verification destination (tempering stays as CIP-0007 long-term story)
- lamd (N/A as before)
- Publishing lynguine 0.3.0 / vongole 1.0.0 marketing release (may follow; not a gate for sole restricted)

## Implementation Plan

1. **Accept** CIP-001E, vongole CIP-0002, referia CIP-0028 together
2. **Finalize inventory** table (A/B/C) in this CIP’s Implementation Status
3. **Patch CIP-0007** Phase 5 section to reference these three CIPs and drop the 2027-06-30 date
4. **Drive Wave 1–3** via referia/vongole backlog tasks created only after Accept
5. **Close** when referia exception set is empty, default profile is restricted, and CIP-0007 Phase 5 checklist is checked

## Backward Compatibility

- Configs using referia `liquid` must switch to `render_liquid` (or keep a short deprecation alias that still calls the free/access path — prefer hard cut in Wave 1 if call sites are few)
- Configs calling **C** names from YAML must move to Python drivers or lose those YAML steps
- Restricted-sole will fail closed on any remaining unregistered name (desired)

## Testing Strategy

- lynguine: no new engine behaviour required beyond documenting access names used by the collapse
- Cross-repo: referia tests assert empty `_BOUND_METHOD_REGISTRY_EXCEPTIONS` and `compute_profile == "restricted"` by default
- vongole harness: each **B** admission has L0/L1 evidence and restricted resolution
- Grep/CI tripwire: no new `default_args: {data: self}` or `function: self._` registry entries in referia

## Related Requirements

- [REQ-0006](../requirements/req0006_clear-architectural-boundaries.md) — package boundaries; Phase 5 finishes the assessment side of that split

## Implementation Status

- [ ] Inventory A/B/C locked
- [ ] CIP-0007 Phase 5 text updated to point here
- [ ] Wave 1 (A + thin B) complete
- [ ] Wave 2 (B + drop C from YAML) complete
- [ ] Wave 3 (sole restricted) complete
- [ ] CIP-0007 Phase 5 checklist checked; this CIP Closed

## References

- [CIP-0007](./cip0007.md) — parent architecture; Phase 5
- [vongole CIP-0002](https://github.com/lawrennd/vongole/blob/main/cip/cip0002.md)
- [referia CIP-0028](https://github.com/lawrennd/referia/blob/main/cip/cip0028.md)
- referia `_BOUND_METHOD_REGISTRY_EXCEPTIONS` in `referia/assess/compute/__init__.py`

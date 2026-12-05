---
id: "2026-12-05_vongole-verification-tempering-sketch"
title: "Sketch vongole admission tempering gates vs lean verification destination"
status: "In Progress"
priority: "High"
created: "2026-12-05"
last_updated: "2026-12-05"
category: "infrastructure"
related_cips: ["0007"]
owner: "lawrennd"
dependencies:
- "2026-10-18_inventory-referia-compute-for-vongole"
tags:
- backlog
- infrastructure
- vongole
- verification
---

# Task: Vongole verification tempering sketch

> Phase 0 for CIP-0007. Design-only — defines admission gates before `register_component` lands in code.

## Description

Document the **tempering** path toward the CIP-0007 destination where lean verification accompanies every component:

| Now (tempering) | Destination |
|-----------------|-------------|
| Contract (purity, I/O schema, no store writes) | Absorbed into lean checks on all components |
| Restricted-referia harness tests | Ambient / lean where generation quality allows |
| Static allowlists for LLM-authored paths | Part of lean shell |
| Human method review for science-facing/DODS ops | Human steers design; not every admission |

Produce a short design note (prefer `cip/cip0007/verification.md`) that `register_component` can implement against in Phase 2.

## Acceptance Criteria

- [x] Written sketch of initial required gates vs optional/deferred gates (draft: `cip/cip0007/verification.md`)
- [x] Explicit statement that lean-on-all is destination, not Accept-day bar
- [x] Linked from CIP-0007 Phase 0 / Related Work
- [ ] Reviewed by owner; open questions in the note resolved or deferred explicitly
- [ ] No full verification engine implemented in this task

## Related

- CIP: 0007
- Companion: `2026-12-05_restricted-referia-mode-definition`

## Progress Updates

### 2026-12-05

Task created on CIP-0007 Accept.

### 2026-12-05 (draft)

Draft written to `cip/cip0007/verification.md`. Destination clarified: components generated from verified source (not necessarily Python), wrapped behind a shared boundary layer; formal checks come into force as LLM code generation makes them practical (~18 months). Intermediate stages: L0 declared spec → L1 property tests + restricted harness → L2 static checks → L3 differential vs Python reference → L4 verified source. Adds effect classes, versioned gates with back-fill/retirement, implementation kinds, and human spec sign-off. CIP-0007 updated to match. Awaiting review.

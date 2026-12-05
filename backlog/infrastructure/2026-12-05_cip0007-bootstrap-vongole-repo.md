---
id: "2026-12-05_cip0007-bootstrap-vongole-repo"
title: "CIP-0007 Phase 2a: Bootstrap lawrennd/vongole repository and package skeleton"
status: "In Progress"
priority: "High"
created: "2026-12-05"
last_updated: "2026-12-05"
category: "infrastructure"
related_cips: ["0007"]
owner: "lawrennd"
dependencies:
- "2026-12-05_cip0007-phase1-lynguine-compute-prep"
tags:
- backlog
- infrastructure
- vongole
- cip0007
- phase2
---

# Task: Bootstrap vongole repository

> CIP-0007 Phase 2a. Create the package shell; admission API and seed migration are separate tasks.

## Description

Create `lawrennd/vongole` with VibeSafe layout, `pyproject.toml` depending on lynguine, empty/minimal `vongole.Compute` subclass, README stating verified-registry intent, CI, and packaging for an alpha publish path.

## Acceptance Criteria

- [x] Repository `lawrennd/vongole` exists (GitHub + local clone)
- [ ] Package layout (`pyproject.toml`, `src/vongole` or agreed layout)
- [ ] `vongole.Compute` extends `lynguine.assess.compute.Compute` (may expose only lynguine base until seed task)
- [ ] README describes registry / verification intent (not “fat helper library” alone)
- [ ] VibeSafe (or agreed minimal) CIP/backlog/tenets present
- [ ] CI runs install + import smoke test against a supported lynguine version
- [ ] Documented how to install editable alongside lynguine/referia worktrees

## Implementation Notes

- Per-family extras (`nlp`, `llm`, `distance`, `viz`) can be declared empty/stubbed here; filled when seeds land
- No requirement to publish to PyPI in this task (alpha publish may wait until admission + first seeds)
- Local path: `/Users/neil/lawrennd/vongole` — remote `https://github.com/lawrennd/vongole.git`

## Related

- CIP: 0007 Phase 2
- Follow-ons: admission API, seed migrate, harness

## Progress Updates

### 2026-12-05

Task created when breaking CIP-0007 into backlog.

### 2026-12-05 (later)

Empty repo created: first commit `8266628` with stub `# vongole` README on `main`. Skeleton (package, Compute subclass, VibeSafe, CI) still outstanding — task → In Progress.

---
id: "2026-12-05_cip0007-bootstrap-vongole-repo"
title: "CIP-0007 Phase 2a: Bootstrap lawrennd/vongole repository and package skeleton"
status: "Completed"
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
- [x] Package layout (`pyproject.toml`, `vongole/` hatch package)
- [x] `vongole.Compute` extends `lynguine.assess.compute.Compute` (may expose only lynguine base until seed task)
- [x] README describes registry / verification intent (not “fat helper library” alone)
- [x] VibeSafe (or agreed minimal) CIP/backlog/tenets present
- [x] CI runs install + import smoke test against a supported lynguine version
- [x] Documented how to install editable alongside lynguine/referia worktrees

## Implementation Notes

- Per-family extras (`nlp`, `llm`, `distance`, `viz`) declared empty; filled when seeds land
- No PyPI publish in this task
- Local path: `/Users/neil/lawrennd/vongole` — remote `https://github.com/lawrennd/vongole.git`
- Full VibeSafe install (whats-next, templates) deferred; directories + one tenet committed

## Related

- CIP: 0007 Phase 2
- Follow-ons: admission API, seed migrate, harness

## Progress Updates

### 2026-12-05

Task created when breaking CIP-0007 into backlog.

### 2026-12-05 (later)

Empty repo created: first commit with stub README on `main`.

### 2026-12-05 (skeleton)

Package skeleton landed: `0.1.0a1`, `vongole.Compute`, README, MIT license, pytest smoke, GitHub Actions (`uv sync` + import + pytest), minimal VibeSafe slots + `tenets/vongole/verified-component-registry.md`. Task → Completed.

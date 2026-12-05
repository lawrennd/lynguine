---
id: "2026-12-05_cip0007-lynguine-assess-extra-and-selection"
title: "CIP-0007 Phase 3: lynguine[assess] extra, explicit compute selection, restricted available"
status: "Completed"
priority: "High"
created: "2026-12-05"
last_updated: "2026-12-05"
category: "infrastructure"
related_cips: ["0007"]
owner: "lawrennd"
dependencies:
- "2026-12-05_cip0007-bootstrap-vongole-repo"
- "2026-12-05_cip0007-phase1-lynguine-compute-prep"
- "2026-12-05_cip0007-vongole-restricted-harness"
tags:
- backlog
- infrastructure
- vongole
- cip0007
- phase3
---

# Task: Phase 3 — extras, selection, restricted available

> CIP-0007 Phase 3. Opt-in vongole for apps; no implicit import fallback; restricted mode available but not sole.

## Description

Ship `lynguine[assess]` (installs vongole), wire explicit compute selection via DI + interface profile, and expose restricted mode as a selectable profile. Missing or not-installed components raise clear errors naming the extra/profile.

## Acceptance Criteria

- [x] `lynguine[assess]` extra declared; vongole pull from PyPI deferred until vongole is published (git install documented until then)
- [x] Interface/profile selects compute engine explicitly (no try-import vongole fallback)
- [x] Unregistered / wrong-profile function names fail with actionable errors
- [x] Restricted profile available in parallel with unrestricted
- [x] Access-only lynguine install unchanged (tests without vongole still pass)

## Implementation Notes

- Extra: `pyproject.toml` `[project.optional-dependencies] assess = ["vongole>=0.1.0a3"]`
- Selection: `lynguine.assess.select` (`profile_from_interface`, `resolve_compute_cls`, `require_vongole_compute`, `missing_component_hint`)
- Wired into `CustomDataFrame.compute_from_flow` / `from_flow` / `_extract_compute` and `access.io.finalize_data`
- Unknown compute names in `Compute.gcf_` / prep raise via `missing_component_hint`
- Tests: `lynguine/tests/test_cip0007_compute_select.py`

## Related

- CIP: 0007 Phase 3

## Progress Updates

### 2026-12-05

Task created when breaking CIP-0007 into backlog. Status Proposed until Phase 2a–2d land.

### 2026-12-05 (later)

Implemented selection surface and `lynguine[assess]` extra on branch `cip0007-phase1-lynguine-compute-prep`. Tests: `test_cip0007_compute_select.py` + DI suite green (vongole-present case verified with `PYTHONPATH`). Status → Completed.

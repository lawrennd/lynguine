---
id: "2026-12-20_cip0025-development-candidate-composition"
title: "Compose vongole CIP-000A staged candidates under compute_profile='development'"
status: "Completed"
priority: "High"
created: "2026-12-20"
last_updated: "2026-12-20"
category: "features"
related_cips: ["0025"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- compute
- candidates
- vongole
---

# Task: Compose vongole CIP-000A staged candidates under `compute_profile='development'`

## Description

Extend `lynguine.assess.select`, `lynguine.assess.compute.Compute`, and `lynguine.assess.data.CustomDataFrame` to compose `vongole.candidates` when the operator selects `compute_profile="development"` and supplies `candidate_paths`.

## Acceptance Criteria

- [x] `PROFILE_DEVELOPMENT = "development"` added to `VALID_PROFILES` and `_REGISTRY_PROFILES`
- [x] Interface-level `compute_profile: development` (without explicit operator override) and `candidate_paths` are refused
- [x] `Compute` and `CustomDataFrame.from_flow` accept `candidate_paths` and `project_root`, expose candidate `Spec.inputs` in `resolve_arg_types`, and track `candidates_used()`
- [x] Non-development profiles surface `candidate_not_admitted_error` when a candidate name is requested

## Implementation Notes

Implemented in `lynguine/assess/select.py`, `lynguine/assess/compute.py`, and `lynguine/assess/data.py` with tests in `lynguine/tests/test_assess_development_candidates.py`.

## Related

- CIP: 0025

## Progress Updates

### 2026-12-20
Implemented and verified with pytest.

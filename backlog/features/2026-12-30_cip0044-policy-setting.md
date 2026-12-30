---
id: "2026-12-30_cip0044-policy-setting"
title: "Let the operator give a compute policy, and carry it to every engine"
status: "Proposed"
priority: "Medium"
created: "2026-12-30"
last_updated: "2026-12-30"
category: "features"
related_cips: ["0044"]
owner: "Neil Lawrence"
dependencies: []
tags:
- backlog
- compute
- policy
---

# Task: Let the operator give a compute policy, and carry it to every engine

## Description

Add the `compute_policy` and `claim_manifests` arguments, and the scope that carries them to
engines that stores build (CIP-0044, step 3). Nothing is checked yet.

## Acceptance Criteria

- [ ] `Compute`, `Compute.from_flow`, `CustomDataFrame.compute_from_flow` and `CustomDataFrame.from_flow` take both as keyword-only arguments
- [ ] Subclasses that do not know the arguments keep working when no policy is set
- [ ] Loading fails if either name appears in a flow, a store in it, or a flow it inherits from
- [ ] `compute_policy_scope(policy, manifests)` is public, and an engine built inside it has the policy
- [ ] The engine that `access.io.finalize_data` builds for a store has the policy, while loading and while running
- [ ] The scope ends when loading or running ends, including after an error
- [ ] An existing engine passed in with a different policy, or none, is refused
- [ ] With no policy, `vongole.claims` is not imported

## Implementation Notes

- Needs a vongole release that has claims, and a higher minimum version in `pyproject.toml`. The latest, `0.1.0a12`, does not have them.
- Use a context variable, as vongole does in `development_resolution_scope`. The run date uses the same one (`2026-12-30_cip0044-run-date`), so whichever is built first adds it.
- `profile_from_interface` already refuses `candidate_paths` in a flow. Do the same here.
- Stores are also read during a run, by `store_args`, so the scope must cover `run` as well as loading.

## Related

- CIP: 0044

## Progress Updates

### 2026-12-30

Task created with Proposed status.

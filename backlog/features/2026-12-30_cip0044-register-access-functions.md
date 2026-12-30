---
id: "2026-12-30_cip0044-register-access-functions"
title: "Register lynguine's own functions with vongole"
status: "Proposed"
priority: "Medium"
created: "2026-12-30"
last_updated: "2026-12-30"
category: "features"
related_cips: ["0044"]
owner: "Neil Lawrence"
dependencies:
  - "2026-12-29_declare-access-function-effects"
  - "2026-12-30_cip0044-today-render-liquid"
tags:
- backlog
- compute
- policy
---

# Task: Register lynguine's own functions with vongole

## Description

Register the ten functions in `Compute._access_compute_functions_list` to the same standard as
vongole's own: a spec with an effect, L0 and L1 evidence, and claims (CIP-0044, step 5). All of
it is kept in lynguine, next to the code.

## Acceptance Criteria

- [ ] All ten are registered, each with a spec, an effect, examples and stored evidence
- [ ] A test fails if a function is added to the list without them, or if any evidence is out of date
- [ ] A function with out-of-date evidence still runs, with a warning, and fails any policy
- [ ] Evidence for functions that read files includes a digest of the example files
- [ ] Changing a packaged YAML strategy makes the claims for `document_segment` stale
- [ ] Claims are drafted with reasons, for a person to review. None is recorded until they approve it
- [ ] lynguine's manifest is included in its package, and is used by default with vongole's
- [ ] Names, arguments and results in flows do not change, and no function appears twice in the list

## Implementation Notes

- Needs vongole's task `2026-12-30_cip000f-register-lynguine-functions`, and a release that includes it.
- `Compute.resolve_arg_types` uses the specs in vongole's registry to convert arguments. It must leave out entries marked `access`, as vongole's engine does, or registering these functions changes how flows call them.
- vongole's digest of the examples covers a file's path, not its contents. Name the example files in `data_files` as well.
- vongole keeps the reason for missing or out-of-date evidence in `evidence_problem`. lynguine must log the warning.
- Example files must be made up, small, and contain no personal details.
- The functions that read documents need the `documents` extra. Stored evidence must attach without it.
- `document_segment` depends on 21 modules and `render_liquid` on 12. See whether moving a few small helpers, such as `remove_nan`, shortens these lists.
- A strategy file that a flow supplies is not covered. The claim notes must say so.

## Related

- CIP: 0044

## Progress Updates

### 2026-12-30

Task created with Proposed status.

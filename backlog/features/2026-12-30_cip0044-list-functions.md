---
id: "2026-12-30_cip0044-list-functions"
title: "List every function that a flow names"
status: "In Progress"
priority: "High"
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

# Task: List every function that a flow names

## Description

Add `functions_used(interface)` in `lynguine/assess/policy.py`. It returns each compute function
that a flow names, and where (CIP-0044, step 2). It needs no policy and no new vongole release,
so it can be done first. It is useful by itself, for example to see what a flow will run.

## Acceptance Criteria

- [x] It finds functions in `precompute`, `compute` and `postcompute`, given as one entry or a list
- [x] It finds functions in the `compute` of any store, including stores nested in `specifications`
- [x] It finds each function named in `function_args`, in all of those places
- [x] It finds computes inside `view_args` (added while building)
- [x] It includes entries inherited from a parent interface
- [x] Each result says where the name appears, clearly enough to find it in the file
- [x] A flow with no computes gives an empty list, and an entry with no `function` does not raise
- [x] It does not load data, build an engine or change the interface
- [x] It works on a plain mapping as well as an `Interface`

## Implementation Notes

- `Compute.__init__` turns a single entry into a list in place. The listing must not.
- `referia/config/compute_rules.py` already searches stores, `review:` and buttons. Use it as a guide, but only cover keys that lynguine owns. referia adds its own.
- A name may contain a template that is only filled in later. Return it as written. The check at lookup covers the real name.

## Related

- CIP: 0044

## Progress Updates

### 2026-12-30

Task created with Proposed status.

Built on the branch `cip0044-compute-policy`.

- One test loads and runs a flow, and finds that the listing matches the names the engine looks
  up: in a store, all three phases, `function_args` and `view_args`.
- Views were not in the plan. `{compute: {compute: [...]}}` inside `view_args` runs its functions,
  although it gives no value. `{compute: {function: ...}}` runs nothing, but is listed because it
  names a function. See `2026-12-27_unfinished-filter-and-compute-views`.
- A store is any key that a flow loads, or that `store_args` can read.
- For an inherited `input`, the path is the one in the combined configuration, because lynguine
  merges the two inputs. It does not say which file the entry came from.

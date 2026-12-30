---
id: "2026-12-30_cip0044-list-functions"
title: "List every function that a flow names"
status: "Proposed"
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

- [ ] It finds functions in `precompute`, `compute` and `postcompute`, given as one entry or a list
- [ ] It finds functions in the `compute` of any store, including stores nested in `specifications`
- [ ] It finds each function named in `function_args`, in all of those places
- [ ] It includes entries inherited from a parent interface
- [ ] Each result says where the name appears, clearly enough to find it in the file
- [ ] A flow with no computes gives an empty list, and an entry with no `function` does not raise
- [ ] It does not load data, build an engine or change the interface
- [ ] It works on a plain mapping as well as an `Interface`

## Implementation Notes

- `Compute.__init__` turns a single entry into a list in place. The listing must not.
- `referia/config/compute_rules.py` already searches stores, `review:` and buttons. Use it as a guide, but only cover keys that lynguine owns. referia adds its own.
- A name may contain a template that is only filled in later. Return it as written. The check at lookup covers the real name.

## Related

- CIP: 0044

## Progress Updates

### 2026-12-30

Task created with Proposed status.

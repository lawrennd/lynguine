---
id: "2026-12-30_cip0044-policy-checks"
title: "Check functions against the policy, before loading and at lookup"
status: "Proposed"
priority: "Medium"
created: "2026-12-30"
last_updated: "2026-12-30"
category: "features"
related_cips: ["0044"]
owner: "Neil Lawrence"
dependencies:
  - "2026-12-30_cip0044-list-functions"
  - "2026-12-30_cip0044-policy-setting"
tags:
- backlog
- compute
- policy
---

# Task: Check functions against the policy, before loading and at lookup

## Description

Apply the policy (CIP-0044, step 4): check every function that the flow names before reading any
data, then check each one again when `gcf_` looks it up.

## Acceptance Criteria

- [ ] Under `enforce`, a flow that fails raises `PolicyRefusal` before any data is read, and the error names every function that fails
- [ ] Under `report`, failures are logged once for each function, and the output is the same as with no policy
- [ ] With the first check turned off, the check at lookup catches a refused function in every place the listing covers
- [ ] A refused function in the `compute` of a store is never called
- [ ] `on_error: empty` does not hide a refusal
- [ ] Each registry entry says whether it came from lynguine, vongole or a candidate. One with no origin fails
- [ ] A function that a subclass supplies under a vongole name fails
- [ ] A candidate fails, including one called inside a vongole function. A policy never makes a candidate available under `restricted`
- [ ] An engine remembers its results during a run and checks again in the next
- [ ] `Compute.policy_results()` returns the results so far
- [ ] If signatures cannot be checked, both modes raise
- [ ] A flow with no computes passes
- [ ] The time added to `run_all` is measured, with and without a policy

## Implementation Notes

- `plan` catches every exception under `on_error: empty`, except `_NeedsFocusError`. A refusal needs the same treatment.
- vongole raises if given an empty list of names, so do not call it for a flow with no computes.
- `_record_candidate_used` is called when a vongole function uses a candidate internally.
- The first check in a process took about 4 seconds for 59 functions on a busy machine. Check the whole list in one call.
- Until lynguine's own functions are registered, `enforce` refuses any flow that uses one, such as `render_liquid`. The error should make that clear.
- `today` is never registered. Its error should suggest `run_date`.
- Tests use made-up claims and policies.

## Related

- CIP: 0044

## Progress Updates

### 2026-12-30

Task created with Proposed status.

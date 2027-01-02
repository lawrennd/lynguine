---
id: "2027-01-01_cip0048-singleton-stores"
title: "Record the kind of each store, and check it when a store is replaced (CIP-0048)"
status: "Completed"
priority: "High"
created: "2027-01-01"
last_updated: "2027-01-02"
category: "features"
related_cips: ["0048", "0028", "0042"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- assess
- singleton
- typing
---

# Task: record the kind of each store, and check it when a store is replaced

## Description

Steps 1 to 4 of CIP-0048, which are the changes to lynguine. Step 5 moves referia's
assignments to `_set_store`, in its own PR.

## Acceptance Criteria

- [x] Tests cover each method that changes a frame, on each kind of store, with a save and a
      reload
- [x] The kind and row key of each singleton are recorded
- [x] Every assignment to a store in lynguine goes through `_set_store`
- [x] `_table` and `_singleton` check the kind, and `_d` is no longer `Any`
- [x] The lynguine and referia suites pass
- [x] The PR is merged

## Related

- CIP: 0048
- Backlog: `2027-01-01_singleton-output-lost-on-save`, `2027-01-01_loc-cannot-set-whole-row`

## Progress Updates

### 2027-01-01

Steps 1 to 4 are done. lynguine: 2,809 passed, 2 skipped. referia's `main` against this branch:
3,347 passed, 1 skipped, 19 expected failures, no failures.

`ty` gives three errors in referia, and gives the same three with lynguine's `main`. They will
show when referia updates its lock file, so fix them with step 5.

### 2027-01-02

PR #208 is merged, with CI passing. CIP-0048 stays In Progress until step 5, moving referia's
assignments to `_set_store`, is done.

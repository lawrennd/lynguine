---
id: "2026-12-28_view-local-values-leak"
title: "A view's local values are used by later views"
status: "Completed"
priority: "High"
created: "2026-12-28"
last_updated: "2026-12-28"
category: "bugs"
related_cips: ["0042"]
github_prs: [187]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- views
---

# Bug: A view's local values are used by later views

## Description

A view can set `local` values, which override the mapping for that view. `view_to_value`
wrote them into its default argument, which all calls share. Every later view in the same
process then used them, including views of other data frames, until it was restarted.

Two related faults had the same effect on a smaller scale:

- In a `list` or `join`, a view's `local` values were also used by the views after it.
- `display_to_value` wrote `local` values into the mapping it was given.

## Acceptance Criteria

- [x] A view's `local` values apply to that view and the views inside it, and no others
- [x] The caller's `local` and mapping are not changed
- [x] Tests cover each case

## Progress Updates

### 2026-12-28

Found while checking mutable defaults for CIP-0042 step 5, and fixed. No view in the
lynguine or referia code and configuration was found to rely on the old behaviour.

### 2026-12-28 (CI)

PR 187 passes CI and is merged.

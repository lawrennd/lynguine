---
id: "2026-12-28_to-i-large-and-infinite"
title: "The to_i filter changes large numbers and fails on infinity"
status: "Completed"
priority: "Low"
created: "2026-12-28"
last_updated: "2026-12-28"
category: "bugs"
related_cips: ["0042"]
github_prs: [188]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- liquid
---

# Bug: The to_i filter changes large numbers and fails on infinity

## Description

The `to_i` Liquid filter converted text to a decimal number and then to an integer. A decimal
number holds about 16 digits, so `"12345678901234567"` became `12345678901234568`, with no
warning. `"inf"` and `"1e400"` raised `OverflowError` instead of the `ValueError` that other
invalid input raises.

## Acceptance Criteria

- [x] Whole numbers of any size are converted exactly
- [x] Infinity raises the same error as other invalid input
- [x] Tests cover both, and `"3.7"` is still `3`

## Progress Updates

### 2026-12-28

Found while checking raised errors for CIP-0042 step 5, and fixed.

### 2026-12-28 (CI)

PR 188 passes CI and is merged.

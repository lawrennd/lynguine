---
id: "2026-12-25_cip0031-store-args-docs"
title: "Document store_args in the compute framework docs"
status: "Completed"
priority: "Medium"
created: "2026-12-25"
last_updated: "2026-12-25"
category: "documentation"
related_cips: ["0031"]
owner: "Neil D. Lawrence"
dependencies: ["2026-12-25_cip0031-store-args-wiring"]
tags:
- backlog
- documentation
- compute
---

# Task: Document store_args

> **Note**: Implements CIP-0031 (`store_args`), documentation step.

## Description

Add `store_args` to the argument-source section of
`docs/compute_framework.md`, next to `row_args` and `column_args`:

- one paragraph on what it reads (a column of a declared top-level store,
  read-only, at compute time)
- the spec keys `store`, `column`, `align`, `default`
- the `run_wordlist_floor` example from CIP-0031
- the errors a user will see (unknown store, `store: input`, missing
  column) and the missing-file `default`

## Acceptance Criteria

- [x] `store_args` listed with the other argument sources, including its
      precedence position
- [x] Example YAML matches the implemented behaviour (checked against a
      test)
- [x] Docs build without new warnings

## Implementation Notes

This is the CIP's implementation-plan docs step. Full compression of
CIP-0031 into formal docs happens after it closes.

## Related

- CIP: 0031

## Progress Updates

### 2026-12-25

Task created with Ready status.

### 2026-12-25

`store_args` documented in `docs/compute_framework.md` (overview, compute
keys, argument-type section, precedence, errors). Task marked Completed.

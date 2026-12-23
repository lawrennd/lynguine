---
id: "2026-12-23_cip0033-projection-static-check"
title: "Warn when a declared field uses an inherited column that projection removes"
status: "Ready"
priority: "Medium"
created: "2026-12-23"
last_updated: "2026-12-23"
category: "features"
related_cips: ["0033"]
owner: "Neil D. Lawrence"
dependencies: ["2026-12-23_cip0033-inherit-pushdown"]
tags:
- backlog
- features
- config
- inherit
---

# Task: Warn when a declared field uses an inherited column that projection removes

> **Note**: Implements CIP-0033 (Column projection through inherit), static check.

## Description

When `inherit.select_columns` or `inherit.ignore_columns` is set, compare
the column names declared in the child's compute (`field`, `args`,
`row_args`) and review (`field`) entries with the projection. Log a
warning for each name that the projection removes, naming the column and
the configuration entry that uses it. The check warns and never raises: Liquid
templates can reference arbitrary columns, so it cannot be complete.

## Acceptance Criteria

- [ ] A used-but-projected-out column logs one warning naming the column
      and the entry
- [ ] No warning when the column is kept, or when it is defined by the
      child's own stores
- [ ] No warning and no cost when no `inherit` projection is declared
- [ ] Tests for compute `field` / `args` / `row_args` and review `field`

## Implementation Notes

Must not read files. Operates on `Interface` data only. Distinguish
inherited columns from columns the child defines itself (child `input`,
`cache`, `output`, compute `field`). See CIP-0033 *What the child must
list*.

## Related

- CIP: 0033

## Progress Updates

### 2026-12-23

Task created with Ready status.

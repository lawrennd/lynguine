---
id: "2026-12-23_cip0033-projection-static-check"
title: "Warn when a declared field uses an inherited column that projection removes"
status: "Completed"
priority: "Medium"
created: "2026-12-23"
last_updated: "2026-12-25"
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

- [x] A used-but-projected-out column logs one warning naming the column
      and the entry
- [x] No warning when the column is kept, or when it is defined by the
      child's own stores
- [x] No warning and no cost when no `inherit` projection is declared
- [x] Tests for compute `field` / `args` / `row_args` and review `field`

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

### 2026-12-25

Implemented as `Interface._warn_projected_references`, run by
`_process_parent` after push-down. References checked: compute
`row_args`, `column_args` and string `args` values, and review `field`
(including nested `entries`). Names the child defines (its own spec
`columns` / `select_columns` / renames, compute fields) and join keys are
never reported. To avoid a warning on every new review field or literal
argument, a name is reported only when it is identifiably inherited:
declared by an ancestor (spec column lists, renames, compute and review
fields), named in the child's `ignore_columns`, or a `row_args` /
`column_args` column in a child with no `input` of its own. One warning
per column and entry; never raises. Tests:
`lynguine/tests/test_cip0033_static_check.py` (14). Full suite 1884
passed.

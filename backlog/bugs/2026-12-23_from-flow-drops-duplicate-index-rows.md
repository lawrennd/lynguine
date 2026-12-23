---
id: "2026-12-23_from-flow-drops-duplicate-index-rows"
title: "from_flow drops rows with duplicate index values and only logs a warning"
status: "Completed"
priority: "High"
created: "2026-12-23"
last_updated: "2026-12-23"
category: "bugs"
related_cips: []
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- from_flow
- index
- data-loss
---

# Bug: from_flow drops rows with duplicate index values and only logs a warning

## Description

When the declared index of a flow has repeated values, `from_flow` keeps the
first row for each value and drops the rest. It writes a log warning and
continues, so the caller gets a smaller data set with no visible sign.

With the pods `bmi_steps` file, `index: steps` returns 442 of 682 rows.

A related case has the same effect. Reading a headerless CSV with
`columns: [year, pace]` and `index: year` adds `year` as an empty column,
makes it the index, and reduces the 30-row `olympic_marathon_men` file to one
row.

## Acceptance Criteria

- [x] An interface can ask for an error on duplicate index values
- [x] The error names the index column, the number of rows affected and some example values
- [x] The default behaviour is decided and documented, including any migration for existing configurations
- [x] Naming an index column that is absent from the source raises an error, rather than producing an empty index
- [x] Tests cover both cases above

## Implementation Notes

The code is in `CustomDataFrame.from_flow` (`lynguine/assess/data.py`), under
"Remove duplicates in newdf index". Existing referia configurations may rely
on the current behaviour, so check them before changing the default.

Raising by default fits the *Explicit Infrastructure* tenet better, but that is
a behaviour change.

## Related

- ods [CIP-0009](https://github.com/lawrennd/ods/blob/main/cip/cip0009.md): pods 1.0.0
- `features/2026-12-23_row-number-index`
- `bugs/2026-10-06_from-flow-hardcodes-strict-columns-false`

## Progress Updates

### 2026-12-23

Task created (Proposed) as a prerequisite for ods CIP-0009.

Completed on branch `row-number-index`. `on_duplicate_index: raise` is opt-in.
The default stays `keep_first`, so existing configurations need no migration.
An index column with no values now raises when several rows load. Making
`raise` the default is a separate decision, to be taken after checking existing
referia configurations.

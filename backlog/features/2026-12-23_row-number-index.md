---
id: "2026-12-23_row-number-index"
title: "Explicit row-number index for sources with no natural key"
status: "Completed"
priority: "High"
created: "2026-12-23"
last_updated: "2026-12-23"
category: "features"
related_cips: []
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- feature
- index
- access
- interface
---

# Task: Explicit row-number index for sources with no natural key

## Description

Every flow must name an index column that exists in the source. Many raw
datasets have no such column. `bmi_steps` has only steps, BMI and gender, and
all three repeat, so no valid index can be declared without losing rows.

Add a way to say "number the rows", for example:

```yaml
index:
  type: row_number
  name: row
```

It should be written in the interface, not applied silently when `index` is
missing.

## Acceptance Criteria

- [x] An interface can declare a generated row-number index
- [x] The generated index has a name, and fails clearly if that name is already a column
- [x] All rows are kept, in file order
- [x] Leaving out `index` is still an error, and the message mentions this option
- [x] Behaviour on save and reload is defined and tested
- [x] `bmi_steps` loads with 682 rows

## Implementation Notes

`_finalize_df` currently requires `index` to be a string, so this touches
validation there and any code that reads `details["index"]` directly.

Row numbers identify rows only while the source file is unchanged. The
documentation should say so, especially for writable stores.

## Related

- ods [CIP-0009](https://github.com/lawrennd/ods/blob/main/cip/cip0009.md): pods 1.0.0
- REQ-000C: explicit singleton index
- `bugs/2026-12-23_from-flow-drops-duplicate-index-rows`

## Progress Updates

### 2026-12-23

Task created (Proposed) as a prerequisite for ods CIP-0009.

Completed on branch `row-number-index`. `index: {type: row_number}` is accepted
on input; `name` is optional and defaults to `row`. `bmi_steps` loads with all
682 rows. Output stores use the plain name, so saved numbers are read back
rather than regenerated.

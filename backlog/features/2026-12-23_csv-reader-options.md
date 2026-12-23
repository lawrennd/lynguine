---
id: "2026-12-23_csv-reader-options"
title: "More read options for type: csv"
status: "Proposed"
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
- access
- csv
- io
---

# Task: More read options for type: csv

## Description

`read_csv` passes on `header`, `delimiter`, `quotechar` and dtypes. The pods
loaders also depend on:

| Option | Example in pods |
|--------|-----------------|
| Column names for headerless files | `ceres`, `movielens100k` |
| Text encoding | `football_data`, `uk_apartments` |
| Column selection | `robot_wireless`, `kalinka09_mel` |
| Missing-value markers | `mauna_loa` uses -99.99 |

Without these, simple text files would need custom readers.

## Acceptance Criteria

- [ ] Each option above can be set on a `type: csv` item
- [ ] Option names are documented, with one example each
- [ ] Unknown options are reported rather than ignored
- [ ] Existing configurations read exactly as before
- [ ] A headerless file with supplied names loads all rows under those names

## Implementation Notes

Check first which keys other readers already use for the same idea, such as
`select_columns` in CIP-0033, and reuse them. `columns` already has a meaning
in `_finalize_df`: it adds missing columns. Names for a headerless file
therefore need a separate key or a clear rule.

Whitespace-delimited files already load with `delimiter: '\s+'` in a small
check. Add a test, including lines with leading spaces.

## Related

- ods [CIP-0009](https://github.com/lawrennd/ods/blob/main/cip/cip0009.md): pods 1.0.0
- CIP-0033: column projection through inherit

## Progress Updates

### 2026-12-23

Task created (Proposed) as a prerequisite for ods CIP-0009.

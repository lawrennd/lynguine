---
id: "2026-12-23_two-stage-catalogue-requires-index"
title: "Two-stage data_resources example fails because the catalogue needs an index"
status: "Completed"
priority: "High"
created: "2026-12-23"
last_updated: "2026-12-23"
category: "bugs"
related_cips: ["0009"]
owner: "Neil D. Lawrence"
dependencies: ["2026-12-23_row-number-index"]
tags:
- backlog
- bug
- from_flow
- data-resources
- pods
---

# Bug: Two-stage data_resources example fails because the catalogue needs an index

## Description

The README describes a two-stage flow: fetch `data_resources.json` under
`cache:`, then expand a named entry on `input:`. The checked-in example,
`ods/examples/bmi_steps_lynguine_flow.yml`, fails:

```
ValueError: Missing index field in data frame specification in interface file
```

There are two causes. The example's `input:` declares no index. Adding one is
not enough, because `from_flow` then tries to load the catalogue under `cache:`
as a table, and that has no index either. The catalogue only needs to be on
disk.

## Acceptance Criteria

- [x] An interface can fetch a file without also loading it as a table
- [x] The ods example runs from `Interface.from_file` through `from_flow` and returns 682 rows
- [x] A test runs the complete two-stage flow with a small local catalogue and no network
- [x] The README describes the working form

## Implementation Notes

Existing tests cover `materialise` on its own, not the whole flow. Options
include a materialise-only marker on the `cache:` item, or a `catalogue_url` on
the `data_resources` remote, which ods CIP-0003 mentions as later sugar.

The example in ods needs updating once the form is settled.

## Related

- ods [CIP-0009](https://github.com/lawrennd/ods/blob/main/cip/cip0009.md): pods 1.0.0
- CIP-0009: config-driven remote materialise
- ods CIP-0003: two-stage catalogue flow
- `features/2026-12-23_row-number-index`

## Progress Updates

### 2026-12-23

Task created (Proposed) as a prerequisite for ods CIP-0009.

Completed on branch `two-stage-catalogue`. The catalogue is now declared inside
the `data_resources` remote, with its own `remote:` block, and is never loaded as
a table. The `cache:` form was dropped because `cache:` is a store that lynguine
writes to. Catalogue entries can also no longer write outside the cache
directory. The ods example is updated in a matching ods pull request.

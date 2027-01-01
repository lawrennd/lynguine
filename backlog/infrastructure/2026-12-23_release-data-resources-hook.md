---
id: "2026-12-23_release-data-resources-hook"
title: "Release lynguine with the data_resources hook"
status: "In Progress"
priority: "High"
created: "2026-12-23"
last_updated: "2027-01-01"
category: "infrastructure"
related_cips: ["0009"]
owner: "Neil D. Lawrence"
dependencies: ["2026-12-23_data-resources-url-construction", "2026-12-23_from-flow-drops-duplicate-index-rows", "2026-12-23_two-stage-catalogue-requires-index", "2026-12-23_prompt-stdin-loops-on-eof", "2026-12-23_row-number-index", "2026-12-23_csv-reader-options"]
tags:
- backlog
- release
- pypi
- data-resources
---

# Task: Release lynguine with the data_resources hook

## Description

lynguine 0.1.2 is the latest version on PyPI and does not include
`remote.type: data_resources`. `main` has the hook but still reports version
0.1.2, so a dependent package cannot ask for a version that has it.

pods needs a published version before it can depend on lynguine.

## Acceptance Criteria

- [x] The blocking items listed under dependencies are complete
- [x] The version number is raised and `CHANGELOG.md` updated
- [ ] The release is on PyPI
- [ ] A clean install from PyPI runs the two-stage `bmi_steps` example

## Implementation Notes

Whole-column compute and parameterised catalogue entries are not needed for this
release. The first pods datasets can be ported without them.

## Related

- ods [CIP-0009](https://github.com/lawrennd/ods/blob/main/cip/cip0009.md): pods 1.0.0
- CIP-0009: config-driven remote materialise
- `docs` and `README.md` sections on `remote:`

## Progress Updates

### 2026-12-23

Task created (Proposed) as a prerequisite for ods CIP-0009.

### 2027-01-01

Version raised to 0.2.0 on the branch `release/0.2.0`, from a `main` that includes the
fixes for interrupted writes, dates in JSON stores and false values in Liquid. This
replaces the branch `release-data-resources-hook`. vongole 0.1.0a12 or later is now
needed, because it is the first with `vongole.candidates`. Publishing waits for a GitHub
Release tagged `v0.2.0`.

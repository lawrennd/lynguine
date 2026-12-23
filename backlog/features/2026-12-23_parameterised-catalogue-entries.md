---
id: "2026-12-23_parameterised-catalogue-entries"
title: "Let data_resources entries depend on parameters"
status: "Proposed"
priority: "Medium"
created: "2026-12-23"
last_updated: "2026-12-23"
category: "features"
related_cips: ["0009"]
owner: "Neil D. Lawrence"
dependencies: ["2026-12-23_data-resources-url-construction"]
tags:
- backlog
- feature
- download
- data-resources
- parameters
- pods
---

# Task: Let data_resources entries depend on parameters

## Description

Six pods loaders change the catalogue in memory before downloading, because the
files depend on an argument: `football_data` (season), `uk_apartments` (months),
`f1_2011_practice_qualifying` (race and session), `cmu_mocap` (subject and
motions), `kepler_telescope` (star and quarter) and `pmlr` (volumes).

A fixed `urls` and `files` list cannot describe these. Entries need declared
parameters that can be used in URLs, directories and file names.

## Acceptance Criteria

- [ ] A catalogue entry can declare parameters with defaults and allowed values
- [ ] Parameters can be used in `urls`, `dirs` and `files`
- [ ] A list parameter can expand to several files
- [ ] Values outside the allowed set fail before any download
- [ ] Expanded paths stay inside the cache directory (CIP-000A)
- [ ] Different parameter values do not overwrite each other in the cache
- [ ] `football_data` for one season can be described without Python

## Implementation Notes

`from_flow` already expands Liquid templates in input items from `parameters`
and `constants`. Reuse that mechanism if it fits, rather than adding a second
template language.

`pmlr` is harder: its file list comes from another downloaded file. Treat it as
a separate step, and do not let it hold up the others.

## Related

- ods [CIP-0009](https://github.com/lawrennd/ods/blob/main/cip/cip0009.md): pods 1.0.0
- CIP-0009: config-driven remote materialise
- CIP-000A: path confinement

## Progress Updates

### 2026-12-23

Task created (Proposed) as a prerequisite for ods CIP-0009.

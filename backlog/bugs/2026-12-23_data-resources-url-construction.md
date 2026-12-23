---
id: "2026-12-23_data-resources-url-construction"
title: "data_resources builds wrong URLs for some pods catalogue entries"
status: "Completed"
priority: "High"
created: "2026-12-23"
last_updated: "2026-12-23"
category: "bugs"
related_cips: ["0009"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- download
- data-resources
- pods
---

# Bug: data_resources builds wrong URLs for some pods catalogue entries

## Description

`_dataset_file_jobs` in `lynguine/access/download.py` joins each base URL and
file name with `urljoin`. That differs from pods in two ways:

- When the base URL has no trailing slash, `urljoin` replaces its last path
  segment. `mcycle` becomes `.../csv/motor.csv` instead of
  `.../csv/boot/motor.csv`. `erich_friedman_data` and `cmu_mocap_full` are
  affected in the same way.
- Spaces in file names are not encoded, so `hospitalized_covid` fails with
  "URL can't contain control characters".

Comparing the URLs for all 59 entries in `data_resources.json`, 54 match pods.
Four are wrong as above. The other, `kepler_telescope_base`, has no file list
and is not directly downloadable in either package.

## Acceptance Criteria

- [x] A base URL with or without a trailing slash gives the same result
- [x] Spaces in file and directory names are percent-encoded in the URL but kept in the local file name
- [x] Already-encoded names are not encoded twice
- [x] Tests cover the plain, `dirs` and `suffices` layouts
- [x] The four entries above produce the same URLs as `pods.access.download_data`

## Implementation Notes

pods uses `os.path.join(url, filename).replace(" ", "%20")`. Adding the trailing slash before
`urljoin` and quoting the path part would match it. `suffices` holds query
strings, so those must not be quoted.

## Related

- ods [CIP-0009](https://github.com/lawrennd/ods/blob/main/cip/cip0009.md): pods 1.0.0
- CIP-0009: config-driven remote materialise

## Progress Updates

### 2026-12-23

Task created (Proposed) as a prerequisite for ods CIP-0009.

Fixed on branch `fix-data-resources-urls-and-prompt-eof`. `_join_dataset_url`
replaces `urljoin`. All 58 downloadable entries in the pods catalogue now give
the same URLs as pods.

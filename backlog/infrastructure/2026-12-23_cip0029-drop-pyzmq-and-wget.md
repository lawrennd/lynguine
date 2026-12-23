---
id: "2026-12-23_cip0029-drop-pyzmq-and-wget"
title: "CIP-0029 Phase 2: drop pyzmq and replace wget with urllib"
status: "Completed"
priority: "Medium"
created: "2026-12-23"
last_updated: "2026-12-23"
category: "infrastructure"
related_cips: ["0029"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- infrastructure
- cip0029
- packaging
- dependencies
---

# Task: Drop `pyzmq` and replace `wget` with `urllib`

> **Note**: Backlog tasks are DOING the work defined in CIPs (HOW).

## Description

Remove `pyzmq>=26.0.0` (no imports exist in `lynguine/`) and `wget` from core dependencies. Reimplement `lynguine.util.misc.get_url_file` with standard-library `urllib.request`, keeping its signature and return contract: downloaded path on success, `""` on network failure.

## Acceptance Criteria

- [x] `pyzmq` and `wget` removed from `pyproject.toml`
- [x] `get_url_file` uses `urllib.request` with an explicit timeout; no `import wget` remains
- [x] Unit tests mock `urlopen` and cover default filename, custom directory/filename/extension, and `URLError` returning `""`
- [x] The existing `test_get_url_file_returns_empty_string_when_download_fails` (which patches `lynguine.util.misc.wget.download`) is updated for the new implementation
- [x] `referia` lockfile resolution is checked on Python 3.11 and 3.13 and any `pyzmq` pin moved alongside its `jupyter` dependency

## Implementation Notes

`wget.download` writes into the current working directory and prints a progress bar; the replacement should preserve the file-location behaviour but need not print progress. Note any difference in the return value for URLs with no filename component.

## Related

- CIP: 0029

## Progress Updates

### 2026-12-23

Task created with Ready status when CIP-0029 was accepted.

### 2026-12-23 (implementation)

Completed on branch `cip0029-slim-dependencies`. `get_url_file` now downloads with `urllib.request.urlopen` (30 s timeout) into the working directory, using the url path basename (or `download`), adding a ` (n)` suffix rather than overwriting, and removing a partially written file on failure. Tests cover default naming, no-overwrite, path-less urls, rename with directory/extension, `URLError`, and write failure.

Downstream check: `referia` gets `pyzmq` through `jupyter`, so dropping it here is safe. However `referia/referia/util/misc.py` imports `wget` without declaring it (it came transitively from lynguine). Because `referia` tracks lynguine `main` from git, `referia` must add `wget` (or switch to `urllib`) before or alongside this change landing. `lamd` uses neither package.

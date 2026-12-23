---
id: "2026-12-23_cip0029-gsheets-extra"
title: "CIP-0029 Phase 1: move Google Sheets packages to lynguine[gsheets]"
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
- gsheets
---

# Task: Move Google Sheets packages to `lynguine[gsheets]`

> **Note**: Backlog tasks are DOING the work defined in CIPs (HOW).

## Description

Move `google-api-python-client`, `google-auth-httplib2`, and `gspread-pandas` from `[project].dependencies` to a new `[project.optional-dependencies].gsheets` extra. When `GSPREAD_AVAILABLE` is `False`, `read_gsheet` and `write_gsheet` must raise an explicit `ImportError` naming the extra.

## Acceptance Criteria

- [x] `pyproject.toml` declares `gsheets = [...]` with the three packages and they are removed from core `dependencies`
- [x] `read_gsheet` and `write_gsheet` check `GSPREAD_AVAILABLE` on entry and raise `ImportError("Google Sheets support requires the 'gsheets' extra. Install it with: pip install 'lynguine[gsheets]'")`
- [x] Unit tests simulate `GSPREAD_AVAILABLE = False` via both `read_data({"type": "gsheet", ...})` and `write_data(df, {"type": "gsheet", ...})`
- [x] `import lynguine`, `lynguine.access.io`, and `lynguine.security.credentials` succeed without warnings when `gspread_pandas` is absent
- [x] Full-extras test environment still passes

## Implementation Notes

The import guard already exists in `lynguine/access/io.py`; this task adds the entry-point checks and the packaging change. Check `uv.lock`/lockfile handling when moving dependencies.

## Related

- CIP: 0029

## Progress Updates

### 2026-12-23

Task created with Ready status when CIP-0029 was accepted.

### 2026-12-23 (implementation)

Completed on branch `cip0029-slim-dependencies`. `read_gsheet` and `write_gsheet` are now defined unconditionally and call `_require_gspread()` on entry; previously, without `gspread_pandas`, they were never defined and a gsheet flow failed with `NameError` at dispatch. Tests cover both `read_data` and `write_data` with `GSPREAD_AVAILABLE` patched to `False`. `uv.lock` regenerated.

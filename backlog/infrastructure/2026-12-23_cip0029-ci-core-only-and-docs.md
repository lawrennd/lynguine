---
id: "2026-12-23_cip0029-ci-core-only-and-docs"
title: "CIP-0029 Phase 4: core-only CI job and installation docs"
status: "Completed"
priority: "Medium"
created: "2026-12-23"
last_updated: "2026-12-23"
category: "infrastructure"
related_cips: ["0029"]
owner: "Neil D. Lawrence"
dependencies:
- "2026-12-23_cip0029-gsheets-extra"
- "2026-12-23_cip0029-drop-pyzmq-and-wget"
tags:
- backlog
- infrastructure
- cip0029
- ci
- documentation
---

# Task: Core-only CI job and installation docs

> **Note**: Backlog tasks are DOING the work defined in CIPs (HOW).

## Description

Once Google Sheets packages leave core, CI must prove the slim install works and the full-extras install still passes. Document the extras for users.

## Acceptance Criteria

- [x] `.github/workflows/python-tests.yml` runs a core-only job (no `--extra gsheets`, `documents`, or `parquet`) alongside the full-extras job (`--extra documents --extra parquet --extra gsheets`), on Python 3.11 and 3.13
- [x] Tests that need optional packages skip cleanly (`pytest.importorskip` or markers) in the core-only job
- [x] `README.md` and `docs/` document `lynguine[gsheets]`, `[documents]`, `[parquet]`, `[keychain]`, and `[fake]`
- [x] Codecov upload remains on a single job so coverage is not split

## Implementation Notes

Depends on the packaging changes in the gsheets and pyzmq/wget tasks, otherwise the core-only job will still install the Google stack.

## Related

- CIP: 0029

## Progress Updates

### 2026-12-23

Task created with Ready status when CIP-0029 was accepted.

### 2026-12-23 (implementation)

Completed on branch `cip0029-slim-dependencies`. The workflow matrix now has `install: [full, core]` on Python 3.11 and 3.13; Codecov uploads only from full/3.11. Running the suite on a core-only install found 10 parquet tests failing on missing pyarrow; they now carry a `requires_pyarrow` skip marker. Core-only: 1230 passed, 63 skipped; full: 1506 passed, 1 skipped (both excluding `test_server_mode.py`). README, `docs/getting_started/installation.rst` and `docs/contributing/setup.rst` document the extras; the README's stale claim that vongole needs `[assess]` was corrected.

Job names changed to `full (Python 3.x)` / `core (Python 3.x)`; any branch-protection required-check names must be updated to match.

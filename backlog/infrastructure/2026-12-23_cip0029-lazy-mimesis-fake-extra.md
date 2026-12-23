---
id: "2026-12-23_cip0029-lazy-mimesis-fake-extra"
title: "CIP-0029 Phase 3: lazy-load mimesis and add lynguine[fake] extra"
status: "Completed"
priority: "Low"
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
- fake
---

# Task: Lazy-load `mimesis` and add `lynguine[fake]`

> **Note**: Backlog tasks are DOING the work defined in CIPs (HOW).

## Description

`lynguine/access/io.py` imports `lynguine.util.fake` (and so `mimesis`) at module load, even when no flow uses `type: fake`. Defer the import until first use and add a `fake = ["mimesis>11"]` extra so downstream projects can declare it. Moving `mimesis` out of core `dependencies` is Phase 2 of the CIP's design and is not part of this task.

## Acceptance Criteria

- [x] `import lynguine.access.io` does not load `mimesis` (asserted via `sys.modules` in a test run in a fresh subprocess)
- [x] `read_fake` and the `lynguine.util.fake` helpers still work, including existing tests that monkeypatch generators
- [x] `pyproject.toml` declares `fake = ["mimesis>11"]`; `mimesis` stays in core `dependencies` for now
- [x] Decision on removing `mimesis` from core recorded in the CIP after checking `lamd` and `referia` test suites

## Implementation Notes

Either lazy-import inside `read_fake` or inside `lynguine/util/fake.py` itself. Existing tests patch names on `lynguine.util.fake` and `lynguine.access.io`, so check they still resolve.

## Related

- CIP: 0029

## Progress Updates

### 2026-12-23

Task created with Ready status when CIP-0029 was accepted.

### 2026-12-23 (implementation)

Completed on branch `cip0029-slim-dependencies`. `read_fake` imports `Generate` on first call, so `import lynguine.access.io` no longer loads `lynguine.util.fake` or `mimesis` (checked in a fresh subprocess by `test_importing_io_does_not_load_mimesis`). Added `fake = ["mimesis>11"]`.

Decision: `mimesis` stays in core `dependencies`. `referia` tests (`test_inherit_view.py`, `test_web_reviewer.py`, `test_inherit_reuse.py`, `test_catalog_schedule.py`) use `type: fake` and `referia` declares only `lynguine[documents,parquet]`; `lamd` does not use fake data. Revisit once `referia` declares `lynguine[fake]`.

---
id: "2026-12-27_cip0042-unused-imports"
title: "CIP-0042: Clear the unused imports in the package"
status: "Completed"
priority: "Medium"
created: "2026-12-27"
last_updated: "2026-12-27"
category: "infrastructure"
related_cips: ["0042", "0030"]
github_prs: [180]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- cip0042
- lint
- cleanup
---

# Task: CIP-0042 — unused imports in the package

> **Note**: Backlog tasks are DOING the work defined in CIPs (HOW).

## Description

Ruff's `F401` reports 212 unused imports in the package, outside the tests.

- **184 have no use.** Of these, 117 are one block of imports copied into the six modules
  that CIP-0030 split from `access/io.py`.
- **28 in `access/io.py` are used.** The split modules reach them through `_facade()`, for
  example `_facade().yaml`, and tests patch some of them. Ruff cannot see this.

Do not run `ruff check --fix` on `access/io.py` without the marks. It removes all 28, and
the module then fails to import.

## Acceptance Criteria

- [x] The 184 are removed
- [x] The 28 are marked `# noqa: F401`, with a comment that says why
- [x] `ruff check --select F401` passes on the package, outside the tests
- [x] No removed name is imported or patched through its lynguine module by lynguine,
      referia, vongole, lamd or the IO plugins
- [x] The lynguine suite passes, and the referia suite passes against this branch

## Implementation Notes

The tests' unused imports, `F541`, `F841` and turning on the full `F` rules are the next
part of step 1.

## Related

- CIP: 0042 (step 1), 0030
- Backlog: `2026-12-27_cip0042-duplicate-methods`, `2026-10-11_introduce-ruff-minimal-lint`

## Progress Updates

### 2026-12-27

Task created.

### 2026-12-27 (implementation)

Removed 184 and marked 28. No use of a removed name was found in lynguine, referia,
vongole, lamd, referia-mail or the three IO plugins. Notebooks and scripts elsewhere were
not checked. lynguine: 2,063 passed, 2 skipped. referia against this branch: 2,335 passed,
no failures.

### 2026-12-27 (CI)

PR 180 passes CI and is merged.

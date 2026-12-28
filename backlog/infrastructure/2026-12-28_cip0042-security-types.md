---
id: "2026-12-28_cip0042-security-types"
title: "CIP-0042: Clear the type errors in security/ and require annotations"
status: "Completed"
priority: "Medium"
created: "2026-12-28"
last_updated: "2026-12-28"
category: "infrastructure"
related_cips: ["0042"]
github_prs: [183]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- cip0042
- typing
- security
---

# Task: CIP-0042 — types in `security/`

> **Note**: Backlog tasks are DOING the work defined in CIPs (HOW).

## Description

Four files in `security/` were exempt from ty, with 60 findings between them. Ruff reported
57 missing or loose annotations. Clear both, then check the folder in CI.

## Acceptance Criteria

- [x] No file in `security/` is exempt from ty
- [x] Ruff requires full annotations (`ANN`) in `security/`, and not yet elsewhere
- [x] An unannotated function added to `security/` makes the check fail
- [x] The lynguine suite passes, and the referia suite passes against this branch

## Implementation Notes

- Most findings were arguments that default to `None` but were not declared optional.
- `datetime.utcnow()` is deprecated. `security/_clock.py` replaces it and still returns a
  time without a time zone, because stored credentials and audit logs hold that form.
- `**kwargs: Any` is allowed.

## Related

- CIP: 0042 (step 3)
- Bugs found: `2026-12-28_secure-logging-leaks-and-drops-messages` (fixed),
  `2026-12-28_access-rules-cannot-restrict`, `2026-12-28_credential-migration-tools`,
  `2026-12-28_credential-cache-and-audit-edge-cases`

## Progress Updates

### 2026-12-28

lynguine: 2,098 passed, 2 skipped. referia against this branch: 2,335 passed, no failures.

### 2026-12-28 (CI)

PR 183 passes CI and is merged.

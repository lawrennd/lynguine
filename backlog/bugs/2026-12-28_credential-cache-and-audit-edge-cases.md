---
id: "2026-12-28_credential-cache-and-audit-edge-cases"
title: "Credential cache skips validation, and audit queries can fail"
status: "Proposed"
priority: "Low"
created: "2026-12-28"
last_updated: "2026-12-28"
category: "bugs"
related_cips: ["0042"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- security
---

# Bug: Credential cache skips validation, and audit queries can fail

## Description

- `CredentialManager.get_credential` with a `credential_type` does not validate a value that
  is already cached. The same call fails before the value is cached.
- `CredentialCache.set` with `ttl=0` uses the default of 300 seconds.
- `AuditLogger.query_events` raises `TypeError` if one entry has no timestamp. Other
  malformed lines are skipped.

## Acceptance Criteria

- [ ] A cached value is validated when a type is given
- [ ] `ttl=0` does not cache for the default time
- [ ] An audit entry without a timestamp is skipped
- [ ] Each has a test

## Related

- CIP: 0042

## Progress Updates

### 2026-12-28

Found while annotating `security/`, and reproduced. Not fixed.

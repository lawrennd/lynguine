---
id: "2026-12-28_access-rules-cannot-restrict"
title: "Credential access rules cannot restrict access"
status: "Completed"
priority: "High"
created: "2026-12-28"
last_updated: "2026-12-28"
category: "bugs"
related_cips: ["0042"]
github_prs: [185]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- security
---

# Bug: Credential access rules cannot restrict access

## Description

`AccessPolicy` can only grant access. When no rule grants a request, it uses
`default_access_level`, which is `ADMIN`. So every request is allowed unless the caller also
lowers the default. A user given `READ` can still delete.

The user guide says otherwise. Its example says a developer reading a production credential
"will fail", but it is allowed. The example also calls `controller.set_policy`, which does
not exist. The existing test makes no assertion about a user who should be refused.

## Acceptance Criteria

- [x] Decide whether adding a rule should make the policy refuse by default
- [x] The guide's example runs and does what it says
- [x] A test covers a user who is refused

## Implementation Notes

The default is `ADMIN` "for backward compatibility". One option is to keep that while a
policy has no rules, and to refuse unmatched requests once it has some. lynguine's own calls
use the default policy, which has no rules, so they would not change.

## Related

- CIP: 0042

## Progress Updates

### 2026-12-28

Found while annotating `security/`, and reproduced. Not fixed.

Fixed later the same day. A policy with no rules still allows everything. Once it has a rule,
a request that no rule grants is refused, unless `default_access_level` has been set. The
guide's example is corrected, and a test runs it from the guide. Two other examples that
used names that do not exist are corrected too.

Rules apply only where code calls `authorize_access`. For Google Sheets a refusal did not
stop the read. That is fixed in `2026-12-28_gsheet-refusal-falls-back`.

### 2026-12-28 (CI)

PR 185 passes CI and is merged.

---
id: "2026-12-28_gsheet-refusal-falls-back"
title: "A refused Google Sheets credential falls back to one in the configuration"
status: "Completed"
priority: "High"
created: "2026-12-28"
last_updated: "2026-12-28"
category: "bugs"
related_cips: ["0005"]
github_prs: [185]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- security
- gsheets
---

# Bug: A refused Google Sheets credential falls back to one in the configuration

## Description

`_get_google_sheets_config` in `access/_gsheet.py` asks the access controller before it uses
a stored credential. If the request is refused, it raises `ValueError`. An outer
`except Exception` in the same function catches that, logs a warning and uses plain-text
credentials from the configuration, if there are any. So the sheet is still read or written.

The refused credential itself is not used. Without credentials in the configuration, the
error is "No Google Sheets credentials found", which does not mention the refusal.

This matters more now that access rules can refuse a request.

## Acceptance Criteria

- [x] A refused request stops, whatever is in the configuration
- [x] The error says that access was refused
- [x] Decide whether going over the rate limit should stop too, or still fall back
- [x] A test covers a refusal with plain-text credentials in the configuration

## Implementation Notes

`test_gsheet_sheet_defaults_and_secure_credential_paths` expects the "No Google Sheets
credentials" message for both cases, so it will change.

## Related

- CIP: 0005
- Backlog: `2026-12-28_access-rules-cannot-restrict`

## Progress Updates

### 2026-12-28

Found while fixing the access rules. Not fixed.

Fixed later the same day. A refused request now raises `AccessDeniedError`, and one over the
rate limit raises `RateLimitError`, as they already do for IO plugins. A credential that is
missing or not valid still falls back to the configuration.

### 2026-12-28 (CI)

PR 185 passes CI and is merged.

---
id: "2026-12-28_secure-logging-leaks-and-drops-messages"
title: "Secure logging shows some secrets and drops some messages"
status: "Completed"
priority: "High"
created: "2026-12-28"
last_updated: "2026-12-28"
category: "bugs"
related_cips: ["0042"]
github_prs: [183]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- security
---

# Bug: Secure logging shows some secrets and drops some messages

## Description

Three faults in `security/secure_logging.py`:

- Keys that start `-----BEGIN PRIVATE KEY-----` were not hidden. Google service accounts
  use this format. The pattern required a word before `PRIVATE KEY`, such as `RSA`.
- `SecureLogger` turned every argument into text, so a message with `%d` or `%f` was
  dropped. `exception()` with arguments was dropped when the traceback contained `%`.
- `secure_repr` hid passwords in a string, but not inside a list, an exception or an
  ordinary dictionary value.

## Acceptance Criteria

- [x] All private key formats are hidden
- [x] Messages with numeric arguments, or `%` in the traceback, are logged
- [x] `secure_repr` hides passwords in any object
- [x] The tests fail before the fix

## Related

- CIP: 0042

## Progress Updates

### 2026-12-28

Found while annotating `security/`, and fixed.

### 2026-12-28 (CI)

PR 183 passes CI and is merged.

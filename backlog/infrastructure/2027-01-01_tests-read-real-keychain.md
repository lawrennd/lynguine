---
id: "2027-01-01_tests-read-real-keychain"
title: "A test looks up the master key in the real OS credential store"
status: "In Progress"
priority: "Medium"
created: "2027-01-01"
last_updated: "2027-01-01"
category: "infrastructure"
related_cips: ["0026"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- tests
- security
- macos
---

# Task: Keep the tests away from the real OS credential store

## Description

`test_migrator_initialization` builds a `CredentialMigrator` without a master key, so
lynguine looks for one in the OS credential store. With the `keychain` extra installed
on a Mac, macOS can ask for permission. The test run then waits until someone answers,
and if they allow it, a test is given the real master key.

CI does not show this, because it does not install the `keychain` extra.

Apart from `test_server_mode.py`, which was not checked, this is the only test that
reaches the store. It only reads.

## Acceptance Criteria

- [x] No test uses the real credential store, and nor does a process that a test starts
- [x] This holds for new tests, without each one having to ask for it
- [x] A test fails if the protection is removed, without looking anything up
- [x] Tests that use a fake store still pass

## Implementation Notes

`conftest.py` sets `PYTHON_KEYRING_BACKEND` to keyring's null backend, which finds
nothing and stores nothing.

## Related

- CIP: 0026

## Progress Updates

### 2027-01-01

Task created after a local test run stopped at a macOS permission prompt. Fixed on the
branch `fix/tests-real-keychain`.

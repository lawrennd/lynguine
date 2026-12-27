---
id: "2026-12-28_credential-migration-tools"
title: "Credential migration tools do not work as documented"
status: "Proposed"
priority: "Medium"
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

# Bug: Credential migration tools do not work as documented

## Description

In `security/migration.py`:

- The guide's example passes `~/.lynguine/config/machine.yml`. `~` is not expanded, so it
  fails with "Configuration file not found".
- `rollback` writes the restored file into the backup folder. The configuration itself is
  left as it was, and the log says it was restored.
- `generate_environment_variable_script` does not quote values safely. In bash, `$` and
  backticks in a password are expanded or run. In fish, the quotes in the JSON end the
  string. A credential name with `-` gives an invalid variable name, where the environment
  provider expects `_`.

## Acceptance Criteria

- [ ] The guide's example runs with a `~` path
- [ ] `rollback` restores the original file, or says where it wrote
- [ ] Generated scripts give back the exact value in bash and fish
- [ ] Each has a test

## Related

- CIP: 0042

## Progress Updates

### 2026-12-28

Found while annotating `security/`, and reproduced, except that fish was read and not run.
Not fixed.

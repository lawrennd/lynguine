---
id: "2026-12-28_config-not-utf8-names-no-file"
title: "The error for a configuration file that is not UTF-8 does not name the file"
status: "Completed"
priority: "Low"
created: "2026-12-28"
last_updated: "2026-12-28"
category: "bugs"
related_cips: ["0042"]
github_prs: [188]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- config
---

# Bug: The error for a configuration file that is not UTF-8 does not name the file

## Description

If a configuration file is not UTF-8, `Interface.from_file` and `Interface.from_cwd_file`
raised `UnicodeDecodeError`, which does not say which file is at fault. Invalid YAML raises
`ValueError` with the name of the file.

## Acceptance Criteria

- [x] The error names the file, as it does for invalid YAML
- [x] It is still a `ValueError`, as `UnicodeDecodeError` is
- [x] Tests cover each way of loading a file

## Progress Updates

### 2026-12-28

Found while checking raised errors for CIP-0042 step 5, and fixed.

### 2026-12-28 (CI)

PR 188 passes CI and is merged.

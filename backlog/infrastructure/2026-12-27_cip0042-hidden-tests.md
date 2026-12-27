---
id: "2026-12-27_cip0042-hidden-tests"
title: "CIP-0042: Run the five tests hidden by a later test of the same name"
status: "Completed"
priority: "High"
created: "2026-12-27"
last_updated: "2026-12-27"
category: "infrastructure"
related_cips: ["0042"]
github_prs: [178]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- cip0042
- lint
- testing
---

# Task: CIP-0042 — hidden tests

> **Note**: Backlog tasks are DOING the work defined in CIPs (HOW).

## Description

Five tests share a name with a later test in the same file, so pytest never runs them.
Rename the hidden one in each pair:

| File | Hidden test | New name |
|---|---|---|
| `test_access_io.py` | `test_write_yaml_file` | `test_write_yaml_file_opens_and_dumps_once` |
| `test_assess_data.py` | `test_isseries` | `test_isseries_by_colspecs_type` |
| `test_util_misc.py` | `test_camel_capitalize` | `test_camel_capitalize_cases` |
| `test_util_talk.py` | `test_extract_inputs_file_not_exist` | `test_extract_inputs_file_not_exist_normalised_path` |
| `test_util_talk.py` | `test_extract_inputs_with_includes` | `test_extract_inputs_lists_missing_includes` |

## Acceptance Criteria

- [x] All five run and pass
- [x] No test file defines the same test twice
- [x] A failure caused by a bug in lynguine is fixed there, not in the test
- [x] The full test suite passes

## Implementation Notes

- Rename only. Unused imports and the shadowed methods in `assess/base.py` and
  `config/interface.py` are separate parts of step 1.
- `test_camel_capitalize_cases` has three parameter sets, so seven more tests are
  collected, not five.

## Related

- CIP: 0042 (step 1)
- Backlog: `2026-10-11_introduce-ruff-minimal-lint`

## Progress Updates

### 2026-12-27

Task created.

### 2026-12-27 (implementation)

Four pass once renamed. `test_extract_inputs_lists_missing_includes` failed because of the
test: it said `sample_talk.md` exists but did not supply its contents. It now does, and
checks that includes are followed recursively, as its comment says. No bug was found in
lynguine. Full suite: 2,063 passed, 2 skipped.

### 2026-12-27 (CI)

PR 178 passes CI and is merged.

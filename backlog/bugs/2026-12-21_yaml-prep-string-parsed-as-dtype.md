---
id: "2026-12-21_yaml-prep-string-parsed-as-dtype"
title: "yaml_prep crashes on strings like sha256 digests starting with 08 (pandas 3)"
status: "Completed"
priority: "High"
created: "2026-12-21"
last_updated: "2026-12-21"
category: "bugs"
related_cips: []
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- CoE
- yaml
- pandas3
---

# Bug: `yaml_prep` passes strings to `is_datetime64_dtype`, which raises under pandas 3

> Spawned by CoE `coe/2026-12-21_yaml-prep-sha256-dtype-parse.md`.

## Description

`lynguine.access.io.yaml_prep` checks every value with
`pd.api.types.is_datetime64_dtype(item)`. Under pandas 3.0.x that call hands a
string to numpy as a dtype specification. A string such as `"08f3a9…"` (a
sha256 digest) is evaluated as a Python literal and raises
`SyntaxError: leading zeros in decimal integer literals are not permitted`.
The exception aborts the whole YAML write, so a referia Save of fetched file
records failed. Under pandas 2.2 and 2.3 the same call returns `False`.

## Acceptance Criteria

- [x] `yaml_prep` skips `str` and `bytes` values before the datetime check.
- [x] `pd.Timestamp` values are still formatted as `%Y-%m-%d %H:%M:%S.%f`.
- [x] Regression tests cover `yaml_prep` and `write_yaml_file` with a
      sha256 that starts with `08`; they fail without the fix under pandas 3.
- [x] I/O tests pass under pandas 2.3 (`.venv`) and pandas 3.0 (`py311`).

## Implementation Notes

Fix is a guard at the top of the loop in `yaml_prep`. The package pins
`pandas>=2.3.0,<3`, but the `py311` conda environment had pandas 3.0.3
because its installed lynguine metadata predates that pin (see CoE).

## Related

- CoE: `coe/2026-12-21_yaml-prep-sha256-dtype-parse.md`
- Tests: `lynguine/tests/test_access_io.py::test_yaml_prep_leading_zero_hex_string_survives`,
  `test_write_yaml_file_leading_zero_hex_string`

## Progress Updates

### 2026-12-21

Task created from CoE and completed on branch
`bug-yaml-prep-string-dtype-parse`.

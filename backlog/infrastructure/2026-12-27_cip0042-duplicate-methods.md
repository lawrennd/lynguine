---
id: "2026-12-27_cip0042-duplicate-methods"
title: "CIP-0042: Remove five methods hidden by a later definition"
status: "Completed"
priority: "Medium"
created: "2026-12-27"
last_updated: "2026-12-27"
category: "infrastructure"
related_cips: ["0042", "0017"]
github_prs: [179]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- cip0042
- lint
- cleanup
---

# Task: CIP-0042 — methods defined twice

> **Note**: Backlog tasks are DOING the work defined in CIPs (HOW).

## Description

Five methods are defined twice in the same class. Python keeps the later definition, so
the earlier one never runs. Remove the earlier one, after checking that it is not the
better version.

| Class | Method | Earlier definition |
|---|---|---|
| `DataObject` | `get_subindex`, `set_subindex` | placeholders that raise `NotImplementedError` |
| `DataObject` | `isseries` | does the same as the later one |
| `_HConfig` | `__iter__` | gives the same keys in the same order |
| `Interface` | `default_config_file` | returns `_linguine.yml`, a typo noted in CIP-0017 |

## Acceptance Criteria

- [x] Each pair is compared before anything is removed
- [x] The methods that run today are unchanged
- [x] `ruff check --select F811` reports no method in `assess/base.py` or
      `config/interface.py`
- [x] The full test suite passes

## Implementation Notes

`itertools.chain` was used only by the earlier `__iter__`, so its import goes too. Other
unused imports are a separate part of step 1.

## Related

- CIP: 0042 (step 1), 0017
- Backlog: `2026-12-27_cip0042-hidden-tests`

## Progress Updates

### 2026-12-27

Removed all five. The compiled methods of every class in both modules are the same before
and after.

### 2026-12-27 (CI)

PR 179 passes CI and is merged.

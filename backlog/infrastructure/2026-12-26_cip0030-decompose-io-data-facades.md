---
id: "2026-12-26_cip0030-decompose-io-data-facades"
title: "Decompose access/io.py and assess/data.py behind stable facades"
status: "Completed"
priority: "High"
created: "2026-12-26"
last_updated: "2026-12-26"
category: "infrastructure"
related_cips: ["0030"]
owner: "lawrennd"
dependencies: []
tags:
- backlog
- cip0030
- refactoring
---

# Task: Decompose access/io.py and assess/data.py behind stable facades

## Description

Implement CIP-0030: split `lynguine/access/io.py` and `lynguine/assess/data.py` into focused internal modules while keeping the existing public import paths. Behaviour stays unchanged. One extraction slice per change set.

## Acceptance Criteria

- [x] Access format leaves extracted (`_gsheet`, `_bibtex_tex`, `_yaml_markdown`, `_tabular`)
- [x] Directory and stack operators extracted; `io.py` keeps flow dispatch
- [x] `assess/base.py` and `assess/views.py` extracted
- [x] `from_flow` orchestrates `flow_loader` stage helpers
- [x] Facade `__all__` contract tests pass
- [x] Full existing test suite passes unmodified
- [x] Sphinx `-W` resolves public symbols on the facades

## Implementation Notes

Tests patch names on `lynguine.access.io` and `lynguine.assess.data`. Moved callables stay re-exported. Internal callers look up helpers on the facade module so monkeypatches still intercept.

## Related

- CIP: 0030

## Progress Updates

### 2026-12-26

Task created after CIP-0030 acceptance.

### 2026-12-26 (implementation)

CIP-0030 implemented, verified (1957 passed, 1 skipped; Sphinx `-W` clean), closed, and compressed. Task marked Completed.

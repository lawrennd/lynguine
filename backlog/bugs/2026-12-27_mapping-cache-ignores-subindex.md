---
id: "2026-12-27_mapping-cache-ignores-subindex"
title: "Tallies repeat one entry, because the mapping cache ignores the subindex"
status: "Completed"
priority: "High"
created: "2026-12-27"
last_updated: "2026-12-28"
category: "bugs"
related_cips: ["0016"]
github_prs: [182]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- assess
- views
---

# Bug: tallies repeat one entry, because the mapping cache ignores the subindex

## Description

`mapping()` keeps its result until the index or a value changes. Changing the subindex or
the selector did not clear it, so a series kept returning the first entry it had read.

A tally moves the subindex to each entry in turn. With `which: all`, a series of three
entries gave the first one three times, with no error. The cache was added for CIP-0016 on
2026-10-22, and v0.1.2 is the first release with the fault.

## Acceptance Criteria

- [x] `mapping()` follows `set_subindex` and `set_selector`
- [x] A tally gives the text of each entry
- [x] The tests fail before the fix

## Related

- CIP: 0016
- Backlog: `2026-12-27_tally-which-options-fail`, which was being fixed when this was found

## Progress Updates

### 2026-12-27

`set_subindex` and `set_selector` now clear the cache, as `set_index` already did.

### 2026-12-28 (CI)

PR 182 passes CI and is merged.

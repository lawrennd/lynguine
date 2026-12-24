---
id: "2026-12-24_explode-keyless-lists"
title: "Explode lists of keyless mappings with position, source field and composite key"
status: "Completed"
priority: "High"
created: "2026-12-24"
last_updated: "2026-12-24"
category: "features"
related_cips: ["0035"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- feature
- explode
- access
---

# Task: Explode lists of keyless mappings with position, source field and composite key

## Description

Implement CIP-0035. Extend `explode_list_field` so that `field` may be a
list of fields, with `source` recording which field each child came from,
`position` recording the 1-based place of each item in its list, and
`key` building the child index from named columns joined by
`key_separator`. Add `explode_from_spec`, which validates the explode
mapping, and route both the input read path (`finalize_data`) and the
write path (`reshape_for_write`) through it.

## Acceptance Criteria

- [x] `field: [author, editor]` with `source: role` explodes both lists into one grain
- [x] `position` is 1-based and restarts per parent and per source field
- [x] `key` builds a unique child index; missing or null components raise
- [x] Partially missing list fields raise; all missing keeps the CIP-0020 skip
- [x] Collisions of `source`, `position` or the index with item keys or `inherit` raise
- [x] Unknown explode keys raise
- [x] Read and write paths share `explode_from_spec`
- [x] Existing CIP-0014 explode tests pass unchanged
- [x] Parquet round trip of a list-of-struct `author` column explodes correctly

## Implementation Notes

Fixture shape follows a PMLR citeproc paper record: `id`, `volume`,
`author: [{given, family}]`, `editor: [{given, family}]`.

## Related

- CIP: 0035
- Consumer: mlresearch/authorsite CIP-0001 stage `02_authorships`

## Progress Updates

### 2026-12-24
Task created on branch `cip0035-explode-keyless-lists`; implementation started.

Implemented and tested: 19 new tests in `lynguine/tests/test_explode_keyless.py`;
full suite 1710 passed, 1 skipped. Completed.

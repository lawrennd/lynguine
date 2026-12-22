---
id: "2026-12-22_cip0028-inherit-along-morphisms"
title: "CIP-0028 Phase 1: inherit.along key morphisms and multi-hop input composition"
status: "Completed"
priority: "High"
created: "2026-12-22"
last_updated: "2026-12-22"
category: "infrastructure"
related_cips: ["0028"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- infrastructure
- cip0028
- inherit
- grain
- access
---

# Task: CIP-0028 Phase 1 — `inherit.along` key morphisms and multi-hop input composition

## Description

Implement `inherit.along` in `lynguine/config/interface.py` and the foreign-key index guard in `lynguine/access/io.py` (`read_hstack`) so multi-grain flows can compose across `explode`, singleton `output`, and `pack` boundaries without silent mis-joins or manual path duplication.

## Acceptance Criteria

- [x] Omitting `along` when parent `output` changes grain (`output.index != input.index`, or parent `output` declares `explode`, `pack`, or singleton `select` against a multi-row input) raises `ValueError` unless `output` appears in `inherit.ignore`.
- [x] `along: output` promotes a clean read-copy of parent `output` (stripping write-time reshape directives and promoting `explode.index` when needed) as the inherited `input`.
- [x] `along: { key: <fk> }` (with optional `normalize: casefold`) builds an `hstack` at child grain with parent `output` on the left and parent `input` merged on `<fk>` (`how: left`) on the right; `read_hstack` handles `<fk>` stored on the right frame's index.
- [x] `along: input` keeps the parent's tall `input` grain and promotes a singleton parent `output` (`select:`) into `constants`; raises `ValueError` if parent `output` is not singleton.
- [x] `along: pack` promotes a clean read-copy of parent `pack` as inherited `input`.
- [x] Multi-hop chains (`A -> B -> C -> D`) compose `self._inherited_input` associatively without re-wrapping child-grain inputs onto ancestor keys.

## Implementation Notes

- Resolve `"input" in self._parent` into a deep copy *before* mutating `self._parent._data` in `Interface._process_parent`, store the composed parent input on `self._inherited_input`, and suppress ancestor `"input"` lookup so `Interface.__getitem__("input")` combines `self._inherited_input` with `self._data.get("input")` once.
- Strip write-only keys (`explode`, `pack`, `also_materialize`, `omit_nested_keys`) when turning `parent.output` or `parent.pack` into a read specification; strip `select` when `along: output` promotes a singleton store to be the child's primary `input` DataFrame.

## Related

- CIP: `0028`
- PRs: []
- Documentation: `cip/cip0028.md`

## Progress Updates

### 2026-12-22

Task created upon acceptance of CIP-0028; status set to In Progress.
Implemented in `lynguine/config/interface.py` and `lynguine/access/io.py` with tests in `lynguine/tests/test_inherit_along.py`; status set to Completed.

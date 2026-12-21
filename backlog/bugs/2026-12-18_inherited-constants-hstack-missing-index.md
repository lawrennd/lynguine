---
id: "2026-12-18_inherited-constants-hstack-missing-index"
title: "Inherited constants merge into an hstack with no index; shared constants dirs hit the path jail"
status: "Completed"
priority: "Medium"
created: "2026-12-18"
last_updated: "2026-12-18"
category: "bugs"
related_cips:
- "000A"
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- inherit
- constants
- path-jail
---

# Task: Inherited constants merge into an hstack with no index

## Description

When a child interface and its parent both declare `constants`, `Interface.__getitem__`
(`lynguine/config/interface.py`, the `key == "constants"` branch) builds
`{"type": "hstack", "specifications": [...]}` without an `index`. The `input` branch
directly above copies `index` from the parent; the constants branch does not.
`_finalize_df` then raises `ValueError: Missing index field in data frame specification
in interface file`. A chain such as `longlisting -> sc-review -> sift2`, where each
level repeats the same criteria `constants`, fails to load.

Related: a shared constants directory outside the review tree
(e.g. `$HOME/OneDrive/referia/applications/criteria/`) is rejected by the CIP-000A
jail with `PathEscapeError`. The earlier inherit fix
(`2026-10-07_inherit-extends-allowed-roots`) only extended allowed roots to inherit
directories, so older applications using the shared criteria pattern no longer load.

Workaround used in `applications/2026-12-17_cst-aiml-uto`: copy the criteria into the
application folder and declare `constants` only at the base review, letting children
inherit it.

## Acceptance Criteria

- [x] Merged constants hstack carries the parent `index` (or identical duplicate
      constants specs are de-duplicated)
- [x] Test: child and parent both declaring the same constants loads without error
- [x] Decide explicitly how shared constants directories are allowed (e.g. an
      explicit, documented allowed-root entry) rather than silently relaxing the jail

## Progress Updates

### 2026-12-18
Task created after the cst-aiml-uto longlisting review failed to load.

Part 1 implemented (index carried through merged constants; tests in
`test_config_interface.py`; fixed `cosntants` typo in the parent-parameters path).
PR: lawrennd/lynguine#107.

Part 2 decided (no code change to the jail). Shared constants directories are allowed
by the **caller** passing them in `allowed_roots`, e.g.
`Interface.from_file(..., allowed_roots=[review_dir, shared_criteria_dir])`. YAML still
cannot enlarge the jail, and `constants` directories do not widen it automatically
(CIP-000A; explicit-infrastructure tenet). Rejected: auto-widening to constants
directories (silent relaxation), and an ambient env-var root list (implicit state).
Sharing via a base interface and `inherit` remains available. Added tests in
`test_access_paths.py` (rejected by default; allowed with explicit roots) and
documented the pattern in the `Interface.from_file` docstring. Applications such as
referia need to pass the shared root themselves. No CIP: this applies the existing
CIP-000A design rather than changing it.

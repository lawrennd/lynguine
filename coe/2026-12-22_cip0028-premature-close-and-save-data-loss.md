---
id: "2026-12-22_cip0028-premature-close-and-save-data-loss"
title: "CIP-0028 closed before verification, bundled unmerged main commits, and missed save round-trip data loss"
class: 1
owner: "Neil D. Lawrence"
status: "Analysed"
created: "2026-12-22"
last_updated: "2026-12-22"
incident_date: "2026-12-22"
spawned_cips: ["0028"]
spawned_backlog:
  - "2026-12-22_cip0028-save-roundtrip-and-inherit-isolation"
spawned_requirements: []
tags:
  - coe
  - cip0028
  - data-loss
  - governance
  - branch-hygiene
---

# CoE: CIP-0028 closed before verification, bundled commits, and missed save round-trip data loss

> **Correction of Error** (CIP-0016). CoEs examine where governance and
> verification broke down and spawn corrective outputs; the code fixes live in
> the reopened CIP-0028 and its spawned backlog task, not in this document.

## Summary

On 2026-12-22 pull request `lawrennd/lynguine#120` merged `CIP-0028` (`inherit.along`
key morphisms, singleton `output` via `select:`, and `save_cache_flows()`).
Post-merge review uncovered four data-loss paths on load-save-reload cycles,
two silent join hazards, and four governance defects: (1) `CIP-0028` was marked
`Closed` and `compressed: true` two minutes after the initial implementation
commit and before three follow-on bugfix commits landed; (2) the PR branch had
been cut from a local `main` carrying four unpushed `CIP-0013` and PDF commits,
bundling unrelated breaking changes into the PR; (3) `CHANGELOG.md` recorded the
`CIP-0013` change while omitting `CIP-0028` altogether; and (4) the CIP text
still named `_inherited_input` after the implementation switched to mutating
`self._parent._data`. No production corpus files were corrupted because
`dods-pub-dialogue` stored embeddings inside `_embed_cache.parquet` with
`drop_incomplete: true`, had a single-row codebook, and listed `cache` in
`inherit.ignore`. We mitigate by reopening `CIP-0028`, spawning a high-priority
bug task with load-save-reload regression tests for all four data-loss cases
and two join guards, syncing `CHANGELOG.md`, and checking `origin/main..HEAD`
before cutting feature worktrees.

## Severity

**Class**: 1

**Blast radius**: Maintainer and contributor workflows across `lynguine` and
downstream multi-grain pipelines (`referia`, `dods-pub-dialogue`). Any external
or future flow that stores output-only columns in an `output.explode` file,
shares a multi-row file across `select:` keys, omits `cache` or `compute` from
`inherit.ignore` across a grain change, or follows the error hint `ignore:
[output]` on a packed parent could lose persisted columns or rows on `save_flows()`.

## Impact

- Four data-loss paths reached `main` in `66b19c8`:
  1. Commit `bee8c18` skipped reading child-grain `output.explode` files in
     `from_flow`, leaving `self._d["output"]` empty so `_merge_output_columns`
     dropped output-only columns on re-save.
  2. `_save_flow_types` wrote a `select:` `Series` as a one-row `DataFrame`,
     deleting sibling rows in multi-row `output` or `parameters` files.
  3. `Interface._process_parent` left `cache` (and sibling cache/write roles)
     and `compute` attached to `self._parent`, allowing a fine-grain child to
     write child-keyed rows into its parent's coarse-grain cache.
  4. `Interface._process_parent` advised adding `output` to `inherit.ignore`
     on grain mismatch, yet placed `delete_from_parent.append("pack")` inside
     `if has_parent_output:`, so ignoring `output` kept the parent's `pack`
     writable by the child.
- PR `#120` carried four unrelated local commits (`39a2dbd`, `cfcc2a9`,
  `b0de681`, `df7f783`) onto `origin/main`, obscuring review boundaries.
- `CHANGELOG.md` lacked an entry for `CIP-0028`, even though grain-changing
  `inherit` without `along:` now raises `ValueError`.

## Timeline

- 2026-12-22 10:17–14:40 UTC — Four `CIP-0013` and PDF commits (`39a2dbd`,
  `cfcc2a9`, `b0de681`, `df7f783`) land on local `main` ahead of `origin/main`.
- 2026-12-22 18:14 UTC — `35f226d` proposes and accepts `CIP-0028` on a branch
  cut from local `main` rather than `origin/main`.
- 2026-12-22 18:44 UTC — `f9e2ad6` implements `inherit.along`, singleton
  `output`, and `save_cache_flows`.
- 2026-12-22 18:46 UTC — `9743e3d` marks `CIP-0028` `Closed` and
  `compressed: true` before end-to-end migration testing finishes.
- 2026-12-22 19:07–19:34 UTC — End-to-end testing in `dods-pub-dialogue`
  exposes three gaps, fixed in `bee8c18`, `92e87c3`, and `6aad9ab` while
  `CIP-0028` remains marked `Closed`. `bee8c18` introduces `is_child_grain_explode`
  without preserving output-only columns across re-save.
- 2026-12-22 19:53 UTC — PR `#120` merges to `main` as `66b19c8`.
- 2026-12-22 20:12 UTC — Independent review of `main` reports the four
  data-loss cases, two silent join gaps, and the four PR/governance defects.

## Evidence / metrics

- Git history on `main`: `git log d73e4dd..66b19c8` shows `9743e3d` ("Close CIP
  and mark documentation compressed") two minutes after `f9e2ad6` and ahead of
  `bee8c18`, `92e87c3`, and `6aad9ab`, plus four non-CIP-0028 commits between
  `d73e4dd` and `35f226d`.
- Code inspection confirming all four data-loss cases:
  - `lynguine/assess/data.py` lines 1525–1541 and 1902–1927 (`is_child_grain_explode`
    vs `_merge_output_columns`).
  - `lynguine/assess/data.py` lines 1883–1900 and 2173–2196
    (`_parameter_series_for_write` overwriting multi-row stores).
  - `lynguine/config/interface.py` lines 888–928 (`delete_from_parent` missing
    `cache`/`compute`, and `pack` deletion nested under `if has_parent_output:`).

## What happened

We closed `CIP-0028` after unit tests passed on first-write paths rather than
after downstream pipeline integration and load-save-reload round-trip tests
completed. A late integration fix (`bee8c18`) stopped loading child-grain
`output.explode` into `self._d["output"]` to avoid grain mixing in memory,
severing the path `_merge_output_columns` used to preserve output-only columns
on re-save, while `select:` writes and `Interface._process_parent` store
detachment were tested on fresh single-row writes rather than pre-populated
files and un-ignored parent caches/packs.

## Incident questions

### Detection

1. **When did you learn there was impact?**
   - 2026-12-22 20:12 UTC, immediately after PR `#120` merged.
2. **How did you learn there was impact?**
   - Post-merge code and replica-test review against `main`.
3. **How can we reduce the time-to-detect in half?**
   - Require every store-reshape or projection feature (`explode`, `pack`,
     `select`, `inherit.along`) to carry a three-step `from_flow` → `save_flows`
     → `from_flow` test against pre-existing multi-row and output-only data
     before a CIP leaves `In Progress`.

### Diagnosis

4. **What was the underlying cause of the impact?**
   - Tests covered fresh-file writes (`data_exists == False`) and happy-path
     `dods-pub-dialogue` configs (which explicitly ignored `cache` and kept
     embeddings in cache dicts), leaving re-save over existing stores and
     default `inherit` detachment untested; in parallel, CIP closure ran ahead
     of downstream validation and branch creation did not check `origin/main`.
5. **Was an internal activity underway during the incident?**
   - Yes: coordinated migration of four repositories (`lynguine`, `vongole`,
     `referia`, `dods-pub-dialogue`) onto `CIP-0028`.
6. **How can we reduce the time-to-diagnose in half?**
   - Keep one branch per CIP cut strictly from `origin/main` so `git diff
     origin/main...HEAD` shows only the CIP's changes, and keep the CIP design
     text (`_process_parent` vs `_inherited_input`) synchronised when the
     implementation approach shifts.

### Mitigation

7. **When did impact return to pre-incident levels (or when will it)?**
   - Upon merging the `cip0028-save-isolation-followup` PR in `lynguine`.
8. **How does the owner know the system/process is properly restored?**
   - Load-save-reload regression tests pass for all four data-loss scenarios
     and both join guards, `referia` and `dods-pub-dialogue` test suites pass
     against the updated `lynguine`, and `CHANGELOG.md` and `cip/cip0028.md`
     match the shipped code.
9. **How did you determine where and how to mitigate?**
   - Reopening `CIP-0028` keeps the full design and round-trip invariants in a
     single authoritative CIP rather than splitting initial behaviour and data
     safety across two documents.
10. **How can we reduce the time-to-mitigate in half?**
    - Use clean `git worktree` checkouts anchored to `origin/main` so fixes can
      be tested and shipped without untangling unrelated working-tree changes.

## 5 Whys

1. **Why** could `save_flows()` lose columns or rows or write into parent stores
   after `PR #120`?
   - Because `is_child_grain_explode` discarded the existing child-grain output
     without stashing it for `_merge_output_columns`, `_parameter_series_for_write`
     wrote only the selected row, and `_process_parent` did not detach `cache`,
     `compute`, or `pack` (when `output` was ignored).
2. **Why** did the `CIP-0028` test suite not catch those four cases?
   - Because the new tests started from missing output files or single-row
     files and focused on first-save creation rather than re-saving over
     pre-existing columns, sibling rows, or un-ignored parent caches/packs.
3. **Why** were late integration fixes (`bee8c18`, `92e87c3`, `6aad9ab`) added
   after `CIP-0028` was already marked `Closed`?
   - Because `CIP-0028` was closed right after unit tests passed in `lynguine`,
     before running the real multi-stage pipeline in `dods-pub-dialogue` and
     pausing at the `Implemented` validation breakpoint.
4. **Why** did `PR #120` also bundle four unrelated `CIP-0013`/PDF commits and
   miss a `CHANGELOG.md` entry?
   - Because the feature worktree was branched from local `main` (which was
     four commits ahead of `origin/main`) without checking `git log
     origin/main..HEAD`, and `CHANGELOG.md` was not part of the pre-PR
     checklist.
5. **Why** did the workflow allow closing the CIP and opening the PR without
   catching those gaps?
   - Because multi-repo urgency compressed the VibeSafe `In Progress` →
     `Implemented` → `Closed` checkpoints into a single pass without a human
     validation pause or a `git log origin/main..HEAD` check.

**Root cause(s)**: Skipping the `Implemented` validation pause caused `CIP-0028`
to be closed before integration and load-save-reload testing finished, while
tests exercised initial writes rather than re-saves over existing state and
branch creation assumed local `main` matched `origin/main`.

## Traceability artifacts missing or incorrect

- [x] Missing backlog task (DO) — no backlog items were created when `CIP-0028`
      moved from `Accepted` to `In Progress`
- [x] Template/runtime drift — `cip/cip0028.md` described `self._inherited_input`
      while `lynguine/config/interface.py` mutated `self._parent._data`
- [x] Other: missing `CHANGELOG.md` entry for `CIP-0028`
- [x] Other: premature `Closed` / `compressed: true` status on `cip/cip0028.md`
- [x] Other: four unrelated commits (`39a2dbd`..`df7f783`) bundled into PR `#120`

## Follow-up outputs

### Backlog tasks

- [x] Fix `CIP-0028` save round-trip data loss, parent cache/compute/pack
      isolation, join validation, and changelog/CIP sync — owner:
      Neil D. Lawrence —
      `backlog/bugs/2026-12-22_cip0028-save-roundtrip-and-inherit-isolation.md`

### CIPs

- [x] Reopen `CIP-0028` (`status: In Progress` → `Implemented`,
      `compressed: false`), align `_process_parent` documentation, and add
      Phase 5 round-trip and isolation invariants — owner: Neil D. Lawrence —
      `cip/cip0028.md`

### Validation tripwires

- [x] Load-save-reload regression tests in `lynguine/tests/test_explode_pack_flow.py`,
      `lynguine/tests/test_singleton_output_reduce.py`, and
      `lynguine/tests/test_inherit_along.py` covering all four data-loss cases,
      `validate="many_to_one"` on foreign-key pullbacks, and child/parent
      `input` grain mismatches — owner: Neil D. Lawrence

## Checklist

- [x] Severity class assigned
- [x] Single-threaded owner named
- [x] Summary written (stand-alone)
- [x] Impact documented
- [x] Timeline documented (required Class 1+; optional Class 0)
- [x] Incident questions answered (Detect / Diagnose / Mitigate)
- [x] 5 Whys completed (abbreviated OK for Class 0; full for Class 1+)
- [x] Missing/incorrect traceability artifacts identified
- [x] Follow-up outputs listed with owners (and created)
- [x] CoE status updated to Analysed once outputs are created
- [ ] CoE status updated to Closed once outputs are implemented

---
id: "2026-12-22_cip0028-save-roundtrip-and-inherit-isolation"
title: "Fix CIP-0028 explode/select save data loss, parent cache/compute/pack isolation, and join guards"
status: "Completed"
priority: "High"
created: "2026-12-22"
last_updated: "2026-12-22"
category: "bugs"
related_cips: ["0028"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- CoE
- cip0028
- inherit
- explode
- select
---

# Bug: CIP-0028 save round-trip data loss, parent cache/compute/pack leakage, and silent join mismatches

> Spawned by CoE `coe/2026-12-22_cip0028-premature-close-and-save-data-loss.md`
> under reopened `CIP-0028`.

## Description

Post-merge review of `lawrennd/lynguine#120` (`CIP-0028`) identified four
ways `save_flows()` / `save_cache_flows()` can overwrite or lose persisted data,
two silent join hazards, and documentation/changelog drift:

1. **Explode re-save drops output-only columns**: `CustomDataFrame.from_flow`
   skips reading an existing child-grain `output.explode` file into
   `self._d["output"]` so parent-grain memory stays unpolluted, leaving
   `_merge_output_columns` with an empty `self._d["output"]` and erasing any
   column stored only in the exploded output file on `from_flow` → `save_flows()`.
2. **Saving a `select:` store deletes sibling rows**: `_save_flow_types`
   writes `_parameter_series_for_write(df, details)` as a one-row `DataFrame`,
   wiping any other keys present in a multi-row `output` or `parameters` file.
3. **Child stages inherit parent `cache` and `compute`**: `Interface._process_parent`
   leaves `cache` (and sibling writable roles) and `compute` attached to
   non-writable parents, letting a fine-grain child write child-indexed rows
   into its parent's coarse-grain cache on `save_flows()` or `save_cache_flows()`.
4. **`ignore: [output]` leaves parent `pack` attached**: `_process_parent`
   nests `delete_from_parent.append("pack")` inside `if has_parent_output:`, so
   following the error message's `ignore: [output]` suggestion leaves the
   parent's `pack` active and `save_flows()` overwrites it.
5. **Silent foreign-key multiplication and child-input grain collapse**:
   `along: {key: <fk>}` merges without `validate="many_to_one"`, and
   `Interface.__getitem__("input")` horizontally stacks a child `input` onto a
   parent `input` even when their `index` grains differ.
6. **Documentation and changelog**: `CHANGELOG.md` lacks a `CIP-0028` entry and
   `cip/cip0028.md` still refers to `self._inherited_input`.

## Acceptance Criteria

- [x] `from_flow` → `save_flows()` → `from_flow` on an `output.explode` stage
      preserves output-only columns (such as `embedding` stored only in the
      exploded output file) without `drop_incomplete` and without mixing child
      rows into `cdf._d["output"]`.
- [x] `from_flow` → `save_flows()` → `from_flow` on a `select:` store (`output`
      or `parameters`) updates only the selected row in an existing multi-row
      file (YAML and Parquet) and preserves all sibling rows and columns; saving
      a new `select:` key appends that row alongside existing rows.
- [x] Non-writable parents detach `pack`, `cache`, `series_cache`,
      `parameter_cache`, `global_cache`, `writedata`, and `writeseries` across
      every `inherit` mode (including `along is None` and `ignore: [output]`),
      and detach `compute` whenever `along` is set or `output` is ignored
      (unless `compute` is explicitly listed in `inherit.append` or
      `inherit.reuse`).
- [x] `along: {key: <fk>}` defaults to `validate: many_to_one` in `read_hstack`
      (including `normalize: casefold`), raising on duplicate parent keys
      rather than multiplying child rows.
- [x] Declaring a child `input:` whose `index` differs from the inherited
      parent `input` (without `on:` or `ignore: [input]`) raises `ValueError`.
- [x] `CHANGELOG.md`, `cip/cip0028.md`, and Sphinx/Markdown docs match the
      shipped implementation.

## Implementation Notes

- Stash clean read-copies of existing child-grain `output.explode` files on
  `cdf._persisted_explode_frames` during `from_flow`; merge output-only columns
  from that snapshot first in `_merge_output_columns`, overlaid by any in-memory
  `self._d["output"]` values, and refresh the snapshot after `save_flows()`.
- In `_parameter_series_for_write`, when `details` declares `select:` and the
  target store exists on disk, read the full store without `select`/`columns`
  filtering, cast to `object`, update or append only the `select` row via
  positional `.iat`, and write back all rows.

## Related

- CIP: `0028`
- CoE: `coe/2026-12-22_cip0028-premature-close-and-save-data-loss.md`

## Progress Updates

### 2026-12-22

Task created from post-merge review and CoE with `In Progress` status.
Implemented fixes, load-save-reload regression tests (100% patch coverage),
`CHANGELOG.md` entry, and doc updates on branch `cip0028-save-isolation-followup`;
moved status to `Completed` while `CIP-0028` awaits validation (`Implemented`).

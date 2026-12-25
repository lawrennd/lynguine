---
id: "2026-12-25_cip0037-variant-gather-flow-test"
title: "parquet_directory: study-shaped flow test and full-suite check"
status: "Completed"
priority: "Medium"
created: "2026-12-25"
last_updated: "2026-12-25"
category: "features"
related_cips: ["0037"]
owner: "Neil D. Lawrence"
dependencies: ["2026-12-25_cip0037-parquet-directory-dispatch"]
tags:
- backlog
- features
- access
- parquet
---

# Task: parquet_directory — variant-gather flow test

> **Note**: Implements CIP-0037, end-to-end validation.

## Description

Write a flow test shaped like the dods-pub-dialogue gather stage: a
`_data/corpus/codebook.parquet` plus `_variants/<name>/_data/corpus/` for
two variants, read through an `Interface` with `type: parquet_directory`,
`index: sourceDirectory`, two source entries and a `columns` projection
that includes array-valued centroid columns.

## Acceptance Criteria

- [x] The read yields one row per branch (primary plus two variants)
- [x] `sourceDirectory` recovers each variant name; the primary row is
      distinct
- [x] Array cells are arrays, and unprojected columns are absent
- [x] The test skips without `pyarrow`
- [x] Full lynguine suite green, including the core (no pyarrow) job

## Implementation Notes

CIP-0036's flow test used `explode_from_spec` on the directory read; here
a full `Interface` flow is feasible because the type is a plain input
store. The dods-pub-dialogue stage is the real end-to-end check, after a
release.

## Related

- CIP: 0037
- dods-pub-dialogue CIP-0003, Stage 2

## Progress Updates

### 2026-12-25

Task created with Ready status.

Completed. Added study-shaped flow tests in
`lynguine/tests/test_parquet_directory_reader.py`:

- `test_variant_gather_interface_flow`: `_data/corpus/codebook.parquet`
  plus `_variants/{k60,k90}/_data/corpus/codebook.parquet` (and distractors),
  read via `Interface.from_file` and `CustomDataFrame.from_flow` with
  `index: sourceDirectory` and projected vector-array centroid columns.
- `test_variant_gather_exclude_skips_variant_branch`: `exclude` omits an
  archived variant branch.
- `test_variant_gather_hstack_with_yaml_stores_and_compute`: joins
  `parquet_directory` (`codebook.parquet`) with `yaml_directory`
  (`lenses.yml` and list-valued `multiverse_arms.yml` under `payload_field`),
  runs a compute step over `sourceDirectory` and the array/list columns, and
  saves a branch summary YAML.
- Propagated `base_directory` and confinement onto nested `specifications` in
  `read_hstack` (and `read_stack`, `read_vstack`, `read_series`,
  `read_wide_flatten`) so multi-store gather flows resolve relative source
  directories when invoked from outside the stage directory, and nested specs
  cannot widen `allowed_roots`.
- Full suite: 1790 passed, 1 skipped; without `pyarrow`, 28 of 33 tests in
  `test_parquet_directory_reader.py` skip cleanly and 5 pass.

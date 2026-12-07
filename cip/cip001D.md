---
author: "Neil D. Lawrence"
created: "2026-11-28"
id: "001D"
last_updated: "2026-12-07"
status: "Closed"
compressed: true
related_requirements: []
related_cips: ["0015"]
tags:
- cip
- access
- performance
- yaml
- parquet
- explicit-infrastructure
title: "Faster store loading: C YAML loader and parquet column projection"
---

# CIP-001D: Faster store loading: C YAML loader and parquet column projection

> **Note**: CIPs describe HOW to achieve requirements (WHAT).
> Use `related_requirements` to link to the requirements this CIP implements.

## Status

- [x] Proposed - Initial idea documented
- [x] Accepted - Approved, ready to start work (2026-11-29)
- [x] In Progress - Actively being implemented
- [x] Implemented - Work complete, awaiting verification
- [x] Closed - Verified and complete
- [ ] Rejected - Will not be implemented
- [ ] Deferred - Postponed

## Summary

Loading declared stores is much slower through lynguine than through the
underlying libraries. We propose two changes to `lynguine.access.io`:

1. Read YAML with the libyaml-backed `CSafeLoader` when it is available,
   falling back to the pure-Python `SafeLoader`.
2. Make the `select_columns` interface option limit what a parquet read
   loads, and avoid converting columns the caller did not ask for.

Neither changes the meaning of any configuration. Both are performance
changes behind existing options.

## Motivation

The `dods-ai-dialogue` pipeline (dialogue CIP-0001, backlog task
`2026-11-28_profile-stage-loads`) profiled each store on a private corpus.
Times are single reads; a GPy test run was using CPU during some of them,
so absolute values are indicative.

| Store | Size | Raw library | `lynguine.access.io` |
|---|---|---|---|
| `chunks.yml` | 4.4 MB | 3.9 s | 56–61 s |
| `turns.yml` | 1.0 MB | 1.1–2.0 s | 15–25 s |
| `scores.yml` | 0.2 MB | 0.5 s | 6–7 s |
| `phrases.yml` | 16.6 MB | 23.8 s | 197 s |
| `grounds.yml` | 7.2 MB | 16.9 s | 158 s |
| `records.parquet` | 139 MB, one row | 10.3 s | 59–146 s |
| `codebook.parquet` | 4.1 MB | 0.07 s | 1.5–2.4 s |

Two causes are visible in the code.

**YAML.** `read_yaml_file` calls `yaml.safe_load(stream)`, the pure-Python
loader. A direct comparison on the same files gives `scores.yml` 4.9 s
(`SafeLoader`) against 0.5 s (`CSafeLoader`), and `turns.yml` 20.6 s
against 1.1 s: roughly 10–19x. The raw column above already uses
`CSafeLoader`; the remaining gap to lynguine is mostly the loader.

**Parquet.** `read_parquet` calls `pq.read_table(filename)` for every
column, then `_python_lists_from_parquet` rebuilds each list cell as nested
Python lists. For `records.parquet` the `embeddings` column is 139 of
139 MB, so the nested conversion dominates (59 s against 10 s raw). Then,
in the post-load step, `select_columns` runs `df.loc[:, select_columns]`.
It therefore cannot reduce I/O or conversion cost: a stage that selects
two small columns still pays for the whole table.

This matters beyond one project. Any pipeline with large YAML stores or
wide parquet stores pays the same cost on every stage that declares them.

## Detailed Description

### 1. C YAML loader

Add a small helper in `lynguine.access.io`:

```python
try:
    from yaml import CSafeLoader as _SafeLoader
except ImportError:
    from yaml import SafeLoader as _SafeLoader
```

and use `yaml.load(stream, Loader=_SafeLoader)` in `read_yaml_file`. The
same helper is used for the other `yaml.safe_load` call sites that read
stores (`documents/strategies/loader.py`, `documents/markdown.py`); small
configuration reads in `config/` can follow for consistency but are not
performance-relevant.

Behaviour: `CSafeLoader` accepts the same safe YAML 1.1 subset. Known
differences are in error messages and some edge-case scalar handling. We
verify equivalence by loading every YAML fixture in the test suite with
both loaders and comparing the parsed objects.

Writes: `safe_dump` is pure Python as well. We measure write time on the
same corpus before deciding whether to use `CSafeDumper` (see Open
questions). Output formatting must not change, because stores are
committed and diffed.

### 2. Parquet column projection

Pass the declared column list to the reader before conversion:

- `read_parquet(details)` reads `select_columns` from `details`. If
  present, it calls `pq.read_table(filename, columns=...)`.
- The declared index column is always included, even if not listed.
- The existing post-load `select_columns` step remains as a final check
  and still raises a clear error when a requested column is missing.
- `_python_lists_from_parquet` runs only on the columns that were read.

This follows the *explicit infrastructure* tenet: the user already states
the columns; we honour that statement earlier instead of reading everything
and discarding most of it.

### 3. Bulk nested-cell conversion (promoted after profiling)

`_python_lists_from_parquet` rebuilds each list cell with a recursive,
per-element `_cell_from_arrow`. Profiling on the benchmark fixture (a
one-row table, `embeddings` cell 10,000 x 1,536 float64) shows this is
about 96% of the read: `pq.read_table` 1.5 s, `to_pandas` 0.3 s, current
conversion 26.5 s. Bulk alternatives take 2.7-3.4 s and return equal
values on that fixture:

| Conversion | Time | Equal to current |
|---|---|---|
| current `_python_lists_from_parquet` | 26.5 s | (reference) |
| `[row.tolist() for row in cell]` | 2.7 s | yes |
| `np.stack(rows).tolist()` | 3.4 s | yes |
| `table.column(...).to_pylist()[0]` | 3.2 s | yes |

(The machine was heavily loaded, so use the ratios of roughly 8-10x, not
the absolute times.) Because this speeds every parquet read, including
stages that need all columns, it is no longer optional and comes before
projection. The replacement must keep the current output exactly:
Python `list` / `float` / `int` / `str` / `None`, no NumPy scalars, and
correct handling of `None` cells, empty lists, ragged inner lists, mixed
`None` inside lists and NaN. Tests cover each.

### Trade-offs

- A hard dependency on libyaml is avoided; the fallback keeps behaviour
  correct, just slower, on installs without it.
- Column projection changes when errors for missing columns appear (now at
  read time for parquet). The message must still name the missing column and
  the available columns.
- Splitting `records.parquet` into an embeddings store and a metadata store
  would also help but is a project data-layout decision, not a lynguine
  change. It stays in dods-ai-dialogue.

### Open questions

- Is `CSafeDumper` output byte-identical to `safe_dump` with the
  settings lynguine passes? If not, we leave writes alone.
- Does any caller rely on `select_columns` retaining columns that the
  reader would not otherwise load (for example, via `add_columns`)?
- Should projection also apply to other formats (CSV)? Out of scope here.

## Implementation Plan

1. **Baseline benchmark**
   - Add a small benchmark script (not part of the default test run) that
     times `read_yaml` and `read_parquet` on generated fixtures: a large
     sequence-of-mappings YAML file and a one-row parquet file with a wide
     nested float column.
2. **C YAML loader**
   - Add the loader helper and use it in `read_yaml_file` and the document
     loaders.
   - Add an equivalence test over the existing YAML fixtures.
3. **Bulk nested conversion**
   - Replace the per-element conversion with a bulk one; test value and
     type equality on the cases listed in design section 3.
4. **Parquet projection**
   - Pass `columns=` from `select_columns`, including the index.
   - Test: selecting a subset yields the same frame as reading everything
     then selecting; missing columns still raise a clear error.
5. **Measure writes**
   - Decide on `CSafeDumper` from measurements.
6. **Re-run the benchmark and the dods-ai-dialogue profile**
   - Record before and after in this CIP.

## Backward Compatibility

No configuration changes. Parsed YAML data should be identical; the
equivalence test guards this. Parquet reads with `select_columns` return
the same frame as before, but missing-column failures surface earlier.
Installs without libyaml keep the current behaviour.

## Testing Strategy

- Equivalence: every YAML fixture parsed with `SafeLoader` and
  `CSafeLoader` yields equal objects.
- Parquet: subset read equals full read followed by selection; index
  always present; missing column error text covers the column name.
- Existing test suite passes (`poetry run pytest`).
- Benchmark before and after on synthetic data of the sizes above.

## Related Requirements

None yet. A candidate requirement: "Declared store reads cost in
proportion to the data a stage uses."

## Implementation Status

- [x] Benchmark script and baseline — `backlog/infrastructure/2026-11-29_store-load-benchmark.md`
- [x] `CSafeLoader` helper and call sites (`lynguine/access/yaml_load.py`) — `backlog/features/2026-11-29_csafeloader-yaml-reads.md`
- [x] YAML equivalence test — same task
- [x] Bulk nested conversion (`ndarray.tolist()` for typed arrays) — `backlog/features/2026-11-29_nested-parquet-conversion.md`
- [x] Parquet column projection (`_parquet_projection` in `read_parquet`) — `backlog/features/2026-11-29_parquet-column-projection.md`
- [x] Parquet projection tests — same task
- [x] Decide on `CSafeDumper`: not adopted. 3.6x faster but not
  byte-identical (non-BMP characters, tabs and trailing spaces in block
  scalars); see `2026-11-29_writes-and-nested-conversion`
- [x] Re-run benchmark and downstream profile on an idle machine — `backlog/infrastructure/2026-11-29_rerun-downstream-profile.md`

### Synthetic benchmark (fixtures; min of 3 runs, 2026-12-05 re-run)

| Case | Before (early CIP) | After (this re-run) |
|---|---|---|
| `read_yaml` 2.9 MB | 9.7 s | 0.49 s |
| `read_yaml` 11.8 MB | 44.7 s | 2.30 s |
| `read_parquet`, all columns (169 MB, 10,000 x 1,536 embeddings) | 11.5 s | 0.73 s |
| `read_parquet` with `select_columns` | 11.3 s | 0.01 s |

### Downstream dods-ai-dialogue corpus (single-store `read_yaml` / `read_parquet`, 2026-12-05)

| Store | Size | Before (`lynguine.access.io`) | After |
|---|---|---|---|
| `chunks.yml` | 4.2 MB | 56–61 s | 0.57 s |
| `turns.yml` | 1.0 MB | 15–25 s | 0.18 s |
| `scores.yml` | 0.2 MB | 6–7 s | 0.03 s |
| `phrases.yml` | 15.8 MB | 197 s | 2.19 s |
| `grounds.yml` | 6.9 MB | 158 s | 1.77 s |
| `records.parquet` (all columns) | 133 MB | 59–146 s | 1.69 s |
| `records.parquet` (`select_columns` without embeddings) | same | ~full cost | 0.02 s |
| `codebook.parquet` | 3.9 MB | 1.5–2.4 s | 0.01 s |

## Notes

**2026-12-05 (In Progress):** Rebased worktree `worktrees/cip001D-faster-store-loading` onto main after CIP-0010 Close. Canonical backlog is the 2026-11-29 task set; duplicate 2026-12-05 stubs abandoned.

**2026-12-05 (Implemented):** Loader, bulk nested conversion, projection, and CSafeDumper decline landed; targeted tests green (99). Status → Implemented.

**2026-12-05 (re-profile):** Synthetic benchmark and dods-ai-dialogue per-store profile re-run; backlog `2026-11-29_rerun-downstream-profile` completed. Ready for Close when validated.

**2026-12-05 (Closed):** Verified via merged lynguine #83. Status → Closed. `compressed: false` — formal doc compression deferred.

## References

- `lynguine/access/io.py`: `read_yaml_file`, `read_parquet`,
  `_python_lists_from_parquet`, `_cell_from_arrow`
- CIP-0015: Declared store encodings: gzip YAML, then parquet
- dods-ai-dialogue CIP-0001 and backlog task `2026-11-28_profile-stage-loads`
  (profiling data)

**2026-12-07 (Compressed):** Distilled into `docs/getting_started/store_loading.rst` — CSafeLoader and parquet select_columns projection. `compressed: true`.

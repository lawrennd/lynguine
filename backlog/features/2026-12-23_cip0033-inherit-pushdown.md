---
id: "2026-12-23_cip0033-inherit-pushdown"
title: "inherit.select_columns / inherit.ignore_columns: validation, push-down and composed checks"
status: "Ready"
priority: "High"
created: "2026-12-23"
last_updated: "2026-12-25"
category: "features"
related_cips: ["0033"]
owner: "Neil D. Lawrence"
dependencies: ["2026-12-23_cip0033-tolerant-reader-projection"]
tags:
- backlog
- features
- config
- inherit
---

# Task: inherit.select_columns / inherit.ignore_columns — validation, push-down and composed checks

> **Note**: Implements CIP-0033 (Column projection through inherit), configuration side.

## Description

In `Interface._process_parent`:

- Accept `inherit.select_columns` and `inherit.ignore_columns`; validate
  (lists of non-empty strings, mutually exclusive, not combined with
  `inherit.writable: true`).
- Walk `composed_input` and set the list plus `projection: partial` on
  every leaf, intersecting with a leaf's own `select_columns` and adding
  keys (`index`, `on`, composed `index`, `inherit.along.key`).
- Reject excluded keys at configuration time.
- Check requests against intermediate hops (ceiling rule): a column that
  a hop excluded raises a `ValueError` naming the hop. Excluding a column
  a hop already removed is a no-op.
- Composed check in `read_hstack` / `read_data`: every requested or
  excluded name must appear in at least one source; suffix-only names
  (for example `score_right`) are rejected. Errors name the column and
  the inherit edge.

## Acceptance Criteria

- [ ] Equivalence: projected frame equals the full frame restricted to
      requested names, their suffixed variants and keys, for single-hop,
      multi-hop, `along: output`, `along: {key: ...}` and series
      inheritance
- [ ] `how: left`, `outer` and `inner` hstacks give the same index as a
      full read
- [ ] Each row of the A → B → C table in CIP-0033 *Propagation* is a test
      case, including the ceiling error
- [ ] A parent's store-level `select_columns` survives two hops
- [ ] Error cases tested: missing from every source, suffix-only name,
      excluded by intermediate hop, excluded key, both forms together,
      `writable: true`
- [ ] Configurations without the new keys read exactly as before

## Implementation Notes

`_process_parent` composes via `_hstack_append_spec` and
`_clean_read_spec`; run the push-down after composition and after the
parent's `_data["input"]` is materialised. No file reads at configuration
time. See CIP-0033 *Push-down at configuration time*, *Multi-hop chains*
and *Propagation*.

## Related

- CIP: 0033
- CIP-0028: `inherit.along` key morphisms and multi-hop inheritance

## Progress Updates

### 2026-12-23

Task created with Ready status.

### 2026-12-25

Re-checked against `main`. Composite readers now pass `base_directory`
and confinement to nested `specifications` (`_propagate_path_context`,
CIP-0037), so push-down only needs to set projection keys on leaves; it
must not copy path context. Leaves of type `parquet_directory` are
treated as read specifications (see the tolerant-reader task).

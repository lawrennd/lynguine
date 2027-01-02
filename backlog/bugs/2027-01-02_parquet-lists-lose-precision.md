---
id: "2027-01-02_parquet-lists-lose-precision"
title: "Parquet stores round lists of numbers to single precision"
status: "Proposed"
priority: "High"
created: "2027-01-02"
last_updated: "2027-01-02"
category: "bugs"
related_cips: ["0015"]
owner: "Neil Lawrence"
dependencies: []
tags:
- backlog
- parquet
- precision
---

# Task: Parquet stores round lists of numbers to single precision

## Description

A column of lists of numbers is always written as `list<float32>`. Seven significant digits
are kept and the rest are lost, with no warning. A single number in a cell keeps double
precision, and so do lists inside a list of mappings.

| Written | Read back |
|---|---|
| `[0.1, 0.3333333333333333]` | `[0.10000000149011612, 0.3333333432674408]` |

CIP-0015 chose single precision for embeddings, where it is right. The same rule now applies
to every list, including money, model scores and lists of whole numbers. A whole number above
16,777,216 can come back changed.

Declaring `dtypes: {column: structured}` avoids the loss, but the column is then read back as
JSON text, not as a list. A JSON store keeps every digit.

## Acceptance Criteria

- [ ] A list of Python floats comes back with the same values
- [ ] A list of whole numbers comes back as whole numbers, with the same values
- [ ] An embedding store can still be written in single precision, and existing stores still read
- [ ] The configuration can say which precision a list column has
- [ ] Tests cover both precisions, for a list and for a list of lists

## Implementation Notes

- `_arrow_list_type` and `_list_column_arrow_types` in `lynguine/access/_tabular.py` choose
  `float32`. numpy `float32` arrays could keep it, and Python floats use double.
- Embeddings usually arrive as Python floats, so the default needs care: changing it doubles
  the size of existing embedding stores. `list_columns` could carry the precision.

## Related

- CIP: 0015
- Backlog: 2026-12-20_parquet-write-numeric-fast-path

## Progress Updates

### 2027-01-02

Found while building a study with numeric lists in its stores. Task created.

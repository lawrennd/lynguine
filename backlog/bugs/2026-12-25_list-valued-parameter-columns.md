---
id: "2026-12-25_list-valued-parameter-columns"
title: "List-valued parameter columns fail the 'all the same' check in _distribute_data"
status: "Completed"
priority: "Medium"
created: "2026-12-25"
last_updated: "2026-12-25"
category: "bugs"
related_cips: []
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- assess
- parameters
---

# Task: List-valued parameter columns fail the 'all the same' check in _distribute_data

## Description

Issue #150: `CustomDataFrame._distribute_data` (`lynguine/assess/data.py`)
checks that a parameter column is constant with

```python
elif all(df[col] == df[col].iloc[0]):
```

When the cells hold lists (for example a constant `ignore_flags: [latex_decoded]`),
pandas compares the Series element-wise against the list instead of against the
list as a single value:

- one row: `Series([['a']]) == ['a']` gives `[False]`, so the check raises
  "Column ... is specified as a parameter column and yet the values of the
  column are not all the same."
- two rows: it raises `ValueError: Lengths must match to compare`.

It surfaces when an inherited stage has an empty input store (an exploded
parent output with zero items). Its parameters arrive as a one-row `constants`
frame, any list-valued constant fails the check, and a valid "nothing to
review yet" state crashes the reviewer (seen in the authorsite DODS study).

Reproducer:

```python
import pandas as pd
df = pd.DataFrame({"p": [["a"]]}, index=["constants"])
all(df["p"] == df["p"].iloc[0])   # False
```

## Acceptance Criteria

- [x] A one-row list-valued parameter column loads without error
- [x] A multi-row list-valued parameter column with identical values loads, and the parameter takes the list value
- [x] A multi-row list-valued column with differing values still raises the "not all the same" error
- [x] Dict-valued cells compare as values in the same way
- [x] Scalar and all-missing parameter columns behave as before
- [x] Full test suite passes

## Implementation Notes

Compare the cell values one at a time with a small module-level helper, rather
than comparing the Series against a list:

```python
first = df[col].iloc[0]
elif all(_same(v, first) for v in df[col]):
```

`_same` uses `==` on the Python objects, guards against numpy arrays (ambiguous
truth value), and treats `None`/NaN as equal. The existing `isna().all()`
branch already handles all-missing columns, so the helper only needs to cover
mixed missing values. Following the explicit-infrastructure tenet, the check
stays strict: differing values still raise.

The check is at the `all(df[col] == df[col].iloc[0])` line in the parameter
branch of `_distribute_data`.

## Related

- Issue: #150
- PRs: to be added

## Progress Updates

### 2026-12-25

Task created from issue #150. Ready for implementation.

Implemented `_same_value` in `lynguine/assess/data.py` and used it in the
parameter branch of `_distribute_data`. Added tests in
`lynguine/tests/test_assess_data.py` (four fail without the fix). Full suite
passes (1896 passed, 1 skipped). Completed.

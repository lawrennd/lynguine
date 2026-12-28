---
id: "2026-12-28_colspecs-changed-by-constructor"
title: "CustomDataFrame changes the colspecs it is given"
status: "Proposed"
priority: "Medium"
created: "2026-12-28"
last_updated: "2026-12-28"
category: "bugs"
related_cips: []
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- customdataframe
---

# Bug: CustomDataFrame changes the colspecs it is given

## Description

If some columns are not in `colspecs`, the `CustomDataFrame` constructor adds them to its
`cache` entry. It does this in the caller's dictionary. If the caller uses the same
dictionary for a second frame with different columns, the constructor fails:

```python
colspecs = {"input": ["a"]}
CustomDataFrame(pd.DataFrame({"a": [1], "b": [2]}), colspecs=colspecs)
# colspecs is now {"input": ["a"], "cache": ["b"]}
CustomDataFrame(pd.DataFrame({"a": [1], "z": [2]}), colspecs=colspecs)
# KeyError: "['b'] not in index"
```

## Acceptance Criteria

- [ ] The caller's `colspecs`, and the lists in it, are not changed
- [ ] No code in lynguine or referia relies on the change
- [ ] A test covers using one `colspecs` for two frames

## Progress Updates

### 2026-12-28

Found while checking mutable defaults for CIP-0042 step 5. Not fixed.

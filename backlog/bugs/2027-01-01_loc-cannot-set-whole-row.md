---
id: "2027-01-01_loc-cannot-set-whole-row"
title: "CustomDataFrame.loc cannot set a whole row"
status: "Proposed"
priority: "Low"
created: "2027-01-01"
last_updated: "2027-01-01"
category: "bugs"
related_cips: ["0042"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- assess
---

# Bug: `CustomDataFrame.loc` cannot set a whole row

## Description

`cdf.loc[row] = value` and `cdf.loc[row, :] = value` raise `TypeError`. Reading with the
same keys works, and so does setting named columns. `_LocAccessor.__setitem__` uses
`slice(None)` for "all columns", then tries to loop over it. ty found this.

CIP-0042 gives the error a clear message but does not add the feature.

## Acceptance Criteria

- [ ] Decide what setting a whole row does when some columns are `input` columns, which
      cannot be modified
- [ ] `cdf.loc[row] = value` and `cdf.loc[row, :] = value` work, or are documented as
      unsupported
- [ ] Column slices such as `cdf.loc[row, "a":"c"] = value` are covered too

## Related

- CIP: 0042
- Backlog: `2027-01-01_cip0042-assess-types`

---
id: "2027-01-01_filter-rows-while-reading-csv"
title: "Keep only matching rows while reading a large CSV"
status: "Proposed"
priority: "Low"
created: "2027-01-01"
last_updated: "2027-01-01"
category: "features"
related_cips: ["0033"]
owner: "Neil Lawrence"
dependencies: []
tags:
- backlog
- csv
- performance
---

# Task: Keep only matching rows while reading a large CSV

## Description

A source can limit which columns are read from a CSV (CIP-0033), but not which rows. Some
public economic tables hold far more rows than a study needs, and every one of them reaches the
frame, where it becomes a record.

| Table | Rows | Rows needed |
|---|---|---|
| EUKLEMS growth accounts, long format | 1.75 million | 37 thousand |
| Atlas of Economic Complexity, by country, product and year | 7.8 million | up to 33 thousand for each year |

Reading is not the problem: each takes a few seconds when only the columns needed are read.
The problem is that the unwanted rows are kept.

Until this exists, a study uses a small access function of its own to read and filter the file.

## Acceptance Criteria

- [ ] A source can declare which values of a column to keep, in its configuration
- [ ] Only matching rows reach the frame, and the file is not held in memory whole
- [ ] A column used only for filtering need not be kept
- [ ] A filter that names a missing column raises a clear error
- [ ] A source with no filter reads exactly as before

## Implementation Notes

- Check first for an existing way to filter on load, so that there is only one syntax.
- pandas can read in chunks, and filter each one. Parquet can filter as it reads.
- This adds to the configuration language, so it may need a CIP of its own.

## Related

- CIP: 0033

## Progress Updates

### 2027-01-01

Found while planning studies of economic data. Task created.

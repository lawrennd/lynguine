---
id: "2027-01-01_today-in-store-ignores-flow-date"
title: "In a store, today ignores the flow's own run date"
status: "Proposed"
priority: "Low"
created: "2027-01-01"
last_updated: "2027-01-01"
category: "bugs"
related_cips: ["0044"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- compute
- dates
---

# Task: In a store, today ignores the flow's own run date

## Description

A flow can set its own constant `run_date`, which is used instead of the application's. The function
`today` follows this in the flow's main computes. In the `compute:` of a store, it gives the
application's date, so one flow can use two dates.

`"{{ run_date }}"` gives the flow's own date in both places.

## Acceptance Criteria

- [ ] With its own `run_date`, a flow gets that date from `today` in main computes and in stores

## Implementation Notes

Each store builds its own engine, which takes the date from the scope that `load_from_flow` opens.
The flow's own date is read after that scope is open.

`today` is deprecated, so this may not be worth fixing if it is to be removed soon.

## Related

- CIP-0044

## Progress Updates

### 2027-01-01

Found while giving referia's pipeline runs a date (referia CIP-0046).

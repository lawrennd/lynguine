---
id: "2027-01-01_tally-repeated-entries"
title: "Tally options fail when a series entry is repeated"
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
- tally
---

# Bug: tally options fail when a series entry is repeated

## Description

If the current subindex appears more than once for a record, `tally_series` fails for
`previous`, `next`, `earlier`, `later` and `others`. `get_loc` then returns a slice or a
mask, not a position. `pop`, `bottom` and `all` work. ty found this.

CIP-0042 gives the error a clear message but does not decide which entry is the current one.

## Acceptance Criteria

- [ ] Decide which of the repeated entries is the current one. `set_value` writes to the
      last of them
- [ ] The five options work with repeated entries, or the error is documented

## Related

- CIP: 0042
- Backlog: `2026-12-27_tally-which-options-fail`, `2027-01-01_cip0042-assess-types`

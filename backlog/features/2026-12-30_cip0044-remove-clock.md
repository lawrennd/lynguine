---
id: "2026-12-30_cip0044-remove-clock"
title: "Remove today, and refuse dates that need the clock"
status: "Proposed"
priority: "Medium"
created: "2026-12-30"
last_updated: "2026-12-30"
category: "features"
related_cips: ["0044"]
owner: "Neil Lawrence"
dependencies: 
  - "2026-12-30_cip0044-run-date"
tags:
- backlog
- compute
- dates
---

# Task: Remove today, and refuse dates that need the clock

## Description

The second half of retiring the clock (CIP-0044, step 5). It must wait until a release has given the
warnings added by `2026-12-30_cip0044-run-date`.

## Acceptance Criteria

- [ ] A release with the warnings is out
- [ ] lynguine has no `today`. A flow that uses it fails with a message that names `run_date`
- [ ] An application can offer its own `today`
- [ ] The `date` filter refuses `"now"`, `"today"` and incomplete dates, with a message that names `run_date`
- [ ] With the clock changed, every compute function in lynguine gives the same result
- [ ] A `deterministic` claim about `render_liquid` is drafted for a person to review
- [ ] The changelog records the removal

## Implementation Notes

- Check first that referia and lamd supply a run date, and that referia has decided whether to offer its own `today`.
- `today` leaves the names reserved in vongole when lynguine stops listing it, but stays in vongole's default list. Change that in vongole.

## Related

- CIP: 0044

## Progress Updates

### 2026-12-30

Task created with Proposed status.

---
id: "2027-01-01_run-date-in-application-args"
title: "A compute inside an application's args does not get the run date"
status: "Completed"
priority: "High"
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

# Task: A compute inside an application's args does not get the run date

## Description

`run_date` is added to a flow's constants only if the flow uses it. `used_by_compute` looks for a
use, and leaves out everything under a key called `args`, because a function is given its `args` as
they are.

An application's own settings can also have a key called `args`, with a whole compute inside it.
referia's `PopulateButton` is written in this way:

```yaml
review:
- type: PopulateButton
  args:
    compute:
      function: render_liquid
      field: note
      row_args:
        day: run_date
```

That use is not found, so the constant is not added. The button then fails on each row with
"Invalid column name 'run_date' in row_args", even though the run has a date.

## Acceptance Criteria

- [x] A compute inside an application's `args` gets the run date
- [x] The `args` of a compute function are still left out, as is `template`

## Implementation Notes

`args` belongs to a function only where the same entry names one, with the key `function`.

## Related

- CIP-0044

## Progress Updates

### 2027-01-01

Found while giving referia's pipeline runs a date (referia CIP-0046).

Fixed. The new test fails without the change, with the error above.

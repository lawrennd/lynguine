---
id: "2026-12-29_liquid-numpy-false-is-true"
title: "A False value from a table counts as true in Liquid conditions"
status: "In Progress"
priority: "High"
created: "2026-12-29"
last_updated: "2027-01-01"
category: "bugs"
related_cips: []
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- liquid
- templates
- dtypes
---

# Bug: A False value from a table counts as true in Liquid conditions

## Description

A value read from a boolean column is a `numpy.bool_`, not a Python `bool`. Liquid does not
recognise `numpy.False_` as false, so `{% if flag %}` shows its content when `flag` is
false. Nothing is raised or logged.

`render_template` with `x` set to each value:

| Value | `{{ x }}` | `{% if x %}` | `{% if x == false %}` | `{% unless x %}` |
| --- | --- | --- | --- | --- |
| `False` | `false` | not shown | shown | shown |
| `numpy.False_` | `False` | **shown** | **not shown** | **not shown** |
| `True` | `true` | shown | not shown | not shown |
| `numpy.True_` | `True` | shown | not shown | not shown |

It also happens for a value inside a list, as in `{% for r in rows %}{% if r.x %}`.

A referia page with `{% if spec_changed %}` in its `viewer:` showed a warning for every
record, although the column was `False` in all of them. Any template that tests a boolean
column can be wrong in this way, including prompts built with `render_liquid`.

## Acceptance Criteria

- [x] `numpy.bool_` values behave like Python `bool` in Liquid output, `if`, `unless` and
      comparisons
- [x] The same holds inside lists and mappings
- [x] The caller's data is not changed
- [x] Existing templates that compare with the text are checked, as `{{ x }}` would change
      from `False` to `false`. The change is noted in the release notes
- [x] Regression tests cover the table above, and a boolean column rendered through
      `view_to_value`, and fail on the current code

## Implementation Notes

- `render_template` in `lynguine/util/liquid.py` is used by the views, `render_liquid` and
  referia's Markdown widgets, so converting values there covers them all.
- `referia/template.py` renders with its own call. Check whether it is still used with table
  data. If so, that needs a task in referia.

Two similar cases are not part of this bug:

- `0` and an empty string count as true in Liquid by design.
- Views leave out missing values, and count an empty string as missing. So `{% if x %}` is
  false for an empty cell, as expected, but `{% if x != "" %}` is true. Use `{% if x %}`.

## Related

- Code: `lynguine/util/liquid.py` (`render_template`), `lynguine/assess/views.py`
  (`mapping`, `liquid_to_value`)

## Progress Updates

### 2026-12-29

Task created with Proposed status. Found on a referia page, and reproduced on `main` with
`render_template` alone.

### 2027-01-01

Fixed on the branch `fix/liquid-numpy-bool`. `render_template` converts numpy
booleans to Python ones, including those inside lists, tuples and dictionaries.
Data is copied only where something changes. For 5,000 rows of 20 columns this
takes about 14 ms.

- Liquid's `default` filter was affected too, and is covered by the tests.
- Templates in the related repos were searched for comparisons with the text
  `"True"` or `"False"`. The only ones found also compare with `true` and
  `false`, so they still work.
- `referia/template.py` is not used. Nothing imports it, and it cannot be
  imported, so it needs no task.
- Liquid does not look inside numpy arrays, so an array of booleans is shown as
  before.

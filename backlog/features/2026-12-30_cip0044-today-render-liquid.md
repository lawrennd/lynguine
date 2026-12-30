---
id: "2026-12-30_cip0044-today-render-liquid"
title: "Make today and render_liquid ordinary functions"
status: "In Progress"
priority: "Medium"
created: "2026-12-30"
last_updated: "2026-12-30"
category: "features"
related_cips: ["0044"]
owner: "Neil Lawrence"
dependencies: []
tags:
- backlog
- compute
- policy
---

# Task: Make today and render_liquid ordinary functions

## Description

vongole refuses bound methods and functions that take the engine. `today` is the first, and
`render_liquid` is the second. Change both so that they can be registered (CIP-0044, step 5).

## Acceptance Criteria

- [x] `today` is a function defined in lynguine that reads the clock when it is called
- [x] `render_liquid` can be called without an engine, and uses the same Liquid settings and filters as now
- [x] Both keep their names, arguments, defaults and results in flows
- [x] `render_liquid(compute, template)` called directly from Python still works, or gives notice that it will stop
- [x] A subclass that adds filters through `add_liquid_filters` still gets them in `render_liquid`
- [x] The subclass's version can be told apart from lynguine's own
- [x] referia's tests pass with the change

## Implementation Notes

- `today` is now `datetime.datetime.now().strftime`, made when the function list is built. During a long run it keeps the date on which the run started. Decide whether anyone relies on that, since a run that crosses midnight would change.
- `render_liquid` only uses `compute._liquid_env`.
- `context` is part of each registry entry, and plans report it as `needs_context`. Check who reads it.
- Neither may start running in worker threads because of this change.

## Related

- CIP: 0044

## Progress Updates

### 2026-12-30

Task created with Proposed status.

Built on the branch `cip0044-compute-policy`.

- `today` is in `lynguine/util/dates.py`, by itself, so that its digest covers one module.
- `render_liquid` without an engine is in `lynguine/util/liquid.py`. The one in
  `lynguine/util/text.py`, which takes the engine, still works.
- An engine whose filters, tags or other Liquid settings have been changed, by any means, uses
  the one that takes the engine. Its entry says `context: True`, so it cannot be registered.
- A run that passes midnight can now give two dates, where it used to give one. Nothing in
  lynguine, referia, lamd or vongole was seen to rely on one date for a whole run.
- referia's tests pass with the change, run in an exported copy of its `main`, except
  `test_candidate_version_reaches_the_record`. That one also fails there without the change.
- Both can be registered through vongole's new `register_access_function`, on its branch
  `cip000F-signed-claims`, and pass L1 on a simple example.

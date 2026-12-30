---
id: "2026-12-30_cip0044-today-render-liquid"
title: "Make today and render_liquid ordinary functions"
status: "Proposed"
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

- [ ] `today` is a function defined in lynguine that reads the clock when it is called
- [ ] `render_liquid` can be called without an engine, and uses the same Liquid settings and filters as now
- [ ] Both keep their names, arguments, defaults and results in flows
- [ ] `render_liquid(compute, template)` called directly from Python still works, or gives notice that it will stop
- [ ] A subclass that adds filters through `add_liquid_filters` still gets them in `render_liquid`
- [ ] The subclass's version can be told apart from lynguine's own
- [ ] referia's tests pass with the change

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

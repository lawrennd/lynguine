---
id: "2026-12-25_measure-run-all-on-authorsite"
title: "Re-time run_all on the authorsite normalise stage after the registry fix"
status: "Proposed"
priority: "Medium"
created: "2026-12-25"
last_updated: "2026-12-25"
category: "features"
related_cips: ["0034"]
owner: "Neil D. Lawrence"
dependencies:
- "2026-12-25_run-all-rebuilds-registry-per-row"
tags:
- backlog
- compute
- performance
---

# Task: Re-time run_all on the authorsite normalise stage

## Description

Issue #145 reports about 8 ms per row for stage `03_normalise` of
mlresearch/authorsite. The synthetic benchmark used for PR #146 reached only
about 1–2 ms per row before the fix, because the local vongole registry was
empty. The rest of the 8 ms has not been located.

Run the real stage with the vongole registry and candidates loaded, before
and after PR #146, and profile what remains.

## Acceptance Criteria

- [ ] Per-row time for 5,000 rows recorded before and after PR #146
- [ ] A cProfile of the remaining per-row cost, sorted by cumulative time
- [ ] Each remaining cost above about 0.5 ms per row has a backlog task or an issue
- [ ] Results posted on issue #145

## Implementation Notes

Suspects not covered by the synthetic benchmark:

- vongole's `gcf_` wraps the function in `wrap_for_development_scope` on
  every row under the development profile
- `resolve_arg_types` looks up the registry and candidates on every row, and
  `_coerce_compute_kwargs` converts every argument
- the frame in the real stage has more stores and columns, and
  `CustomDataFrame.columns` costs grow with column count

## Related

- Issue: #145
- PR: #146

## Progress Updates

### 2026-12-25

Task created (Proposed).

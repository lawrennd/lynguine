---
id: "2026-12-07_cip0020-dods-yaml-restore"
title: "CIP-0020: Restore DODS Wave 2 PopulateButtons + stay-C drivers"
status: "Completed"
priority: "High"
created: "2026-12-07"
last_updated: "2026-12-07"
category: "infrastructure"
related_cips: ["0020"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- cip0020
- dods
- yaml-restore
---

# Task: CIP-0020 — DODS Wave 2 YAML restore + stay-C drivers

## Description

Restore Address PopulateButtons for `segment_dialogue_units` (`01_chunk`) and
`llm_extract_phrases` (`02_extract`) now that vongole CIP-0006 Wave 2 admitted
them as B. Add stay-C study drivers for sequence / multiverse (and document
grain naming via Propose / Compute helpers). Wave 1 buttons already restored
in dods PR #12.

## Acceptance Criteria

- [x] `01_chunk.md` Segment PopulateButton calls `segment_dialogue_units`
- [x] `02_extract.md` Extract / Refresh PopulateButtons call `llm_extract_phrases`
- [x] `scripts/run_sequence.py` and `scripts/run_multiverse.py` invoke stay-C helpers
- [x] Grain naming stays C (comment / README points at Propose or Compute)
- [x] `referia check --root .` error_count=0; smoke tests pass (local)

## Implementation Notes

- Segment is **B**, not access-collapsed A (Accept lock 2026-12-07).
- Do not restore YAML for `run_stories_follow_stories` / `run_analysis_multiverse`.

## Related

- CIP: 0020
- vongole CIP-0006 (Closed)
- dods PR #12 (Wave 1)

## Progress Updates

### 2026-12-07

Task created when CIP-0020 Accepted; implementation started.

### 2026-12-07 (close)

YAML restore + stay-C drivers landed; CIP-0020 Closed after check/smoke
and restricted admission verification.

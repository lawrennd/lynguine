---
id: "2026-11-29_csafeloader-yaml-reads"
title: "Use CSafeLoader for YAML store reads with fallback"
status: "Completed"
priority: "High"
created: "2026-11-29"
last_updated: "2026-11-29"
category: "features"
related_cips: ["001D"]
owner: "Neil D. Lawrence"
dependencies: ["2026-11-29_store-load-benchmark"]
tags:
- backlog
- features
- performance
- yaml
- parquet
---

# Task: Use CSafeLoader for YAML store reads with fallback

> **Note**: Implements CIP-001D (Faster store loading: C YAML loader and parquet column projection).

## Description

Add a helper in `lynguine.access.io` that prefers `yaml.CSafeLoader` and falls back to `SafeLoader`. Use it in `read_yaml_file` and in the document loaders (`documents/strategies/loader.py`, `documents/markdown.py`). Leave small `config/` reads for a later pass.

## Acceptance Criteria

- [x] `read_yaml_file` uses the helper
- [x] Document loaders use the helper
- [x] Equivalence test: every YAML fixture in the suite parses to equal objects with both loaders
- [x] Fallback path tested by simulating missing `CSafeLoader`
- [x] Benchmark shows the speed-up
- [x] `poetry run pytest` passes

## Implementation Notes

Error messages may differ between loaders; check tests that match on YAML error text.

## Related

- CIP: 001D

## Progress Updates

### 2026-11-29
Task created from accepted CIP-001D.

### 2026-11-29 — Implemented

- New module `lynguine/access/yaml_load.py`: `safe_load()` uses
  `CSafeLoader` when PyYAML has libyaml, else `SafeLoader`; imports nothing
  from the rest of lynguine.
- Used by `read_yaml_file` (`access/io.py`), markdown frontmatter
  (`access/documents/markdown.py`) and strategy loading
  (`access/documents/strategies/loader.py`). `config/` reads left alone.
- Tests: `lynguine/tests/test_yaml_load.py` (17): equivalence on tricky
  scalars (booleans, octals, anchors/merges, dates, unicode, NaN, int/float
  keys), every YAML file in the repo (16), unsafe tags rejected, malformed
  input raises `yaml.YAMLError`, fallback path, `read_yaml_file` uses the
  helper. Full suite passes (`lynguine/tests`, run with the repo `.venv`).
- Benchmark (machine still loaded, ratios only), `read_yaml` vs
  pure-Python `SafeLoader`: 2.9 MB 0.79 s vs 2.63 s; 11.8 MB 2.44 s vs
  10.45 s; `read_yaml` now tracks `CSafeLoader` (0.60 s, 2.41 s).
- Benchmark fix: the script now puts its own repository root first on
  `sys.path`. Before this, running it as a script imported whichever
  lynguine was installed, not the checkout. The earlier baseline timings
  used unchanged library code, so they remain valid as the "before" case.

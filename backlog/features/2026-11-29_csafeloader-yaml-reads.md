---
id: "2026-11-29_csafeloader-yaml-reads"
title: "Use CSafeLoader for YAML store reads with fallback"
status: "Proposed"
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

- [ ] `read_yaml_file` uses the helper
- [ ] Document loaders use the helper
- [ ] Equivalence test: every YAML fixture in the suite parses to equal objects with both loaders
- [ ] Fallback path tested by simulating missing `CSafeLoader`
- [ ] Benchmark shows the speed-up
- [ ] `poetry run pytest` passes

## Implementation Notes

Error messages may differ between loaders; check tests that match on YAML error text.

## Related

- CIP: 001D

## Progress Updates

### 2026-11-29
Task created from accepted CIP-001D.

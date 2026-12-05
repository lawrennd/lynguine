---
id: "2026-12-05_cip001d-csafeloader-yaml"
title: "CIP-001D: CSafeLoader helper and YAML store call sites"
status: "Abandoned"
priority: "High"
created: "2026-12-05"
last_updated: "2026-12-05"
category: "infrastructure"
related_cips: ["001D"]
owner: "lawrennd"
dependencies: []
tags:
- backlog
- infrastructure
- cip001d
- yaml
- performance
---

# Task: CSafeLoader for YAML store reads

## Description

Use libyaml-backed `CSafeLoader` when available (fallback `SafeLoader`) for store and document YAML reads: `read_yaml_file`, `documents/strategies/loader.py`, `documents/markdown.py`. Add equivalence coverage over fixtures.

## Acceptance Criteria

- [ ] Shared loader helper prefers `CSafeLoader`, falls back to `SafeLoader`
- [ ] Store/document read call sites use the helper (not bare `yaml.safe_load`)
- [ ] Equivalence test: fixtures parse equally under both loaders when both exist
- [ ] Existing YAML tests still pass

## Implementation Notes

Config/`session_manager`/`security` small reads can follow later; not on the critical store path.

## Related

- CIP: 001D

## Progress Updates

### 2026-12-05

Task created with CIP-001D backlog breakdown.

### 2026-12-05

Abandoned: superseded by the 2026-11-29 CIP-001D backlog already implemented on this worktree.

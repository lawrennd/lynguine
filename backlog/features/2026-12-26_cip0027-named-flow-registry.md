---
id: "2026-12-26_cip0027-named-flow-registry"
title: "Publish and subscribe named flows through the Interface"
status: "Completed"
priority: "High"
created: "2026-12-26"
last_updated: "2026-12-26"
category: "features"
related_cips: ["0027"]
owner: "lawrennd"
dependencies: ["2026-12-26_cip0024-declared-column-dtypes"]
tags:
- backlog
- cip0027
- flow
---

# Task: Publish and subscribe named flows through the Interface

## Description

Implement CIP-0027: a file-backed `FlowRegistry`, `publish.name` on outputs, and reserved builtin `remote.type: flow` on inputs. Registration is explicit. Construction does not write the store.

## Acceptance Criteria

- [x] Publish then subscribe returns the same binding
- [x] Unknown names and path-like names raise
- [x] `from_flow` resolves `remote.type: flow` before read
- [x] `to_flow` publishes after a successful write
- [x] Interfaces without publish/subscribe are unchanged
- [x] Plugins cannot register `flow`

## Related

- CIP: 0027

## Progress Updates

### 2026-12-26

Task created after CIP-0027 acceptance.

### 2026-12-26 (implementation)

CIP-0027 implemented and verified (1981 passed, 1 skipped; Sphinx `-W` clean). Closed and compressed. REQ-0012 marked Validated. Task marked Completed.

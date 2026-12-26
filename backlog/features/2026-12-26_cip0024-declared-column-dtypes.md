---
id: "2026-12-26_cip0024-declared-column-dtypes"
title: "Declared per-column dtypes in interfaces and colspecs"
status: "Completed"
priority: "High"
created: "2026-12-26"
last_updated: "2026-12-26"
category: "features"
related_cips: ["0024"]
owner: "lawrennd"
dependencies: ["2026-12-26_cip0022-python-liquid-3"]
tags:
- backlog
- cip0024
- dtypes
---

# Task: Declared per-column dtypes in interfaces and colspecs

## Description

Implement CIP-0024: optional Interface `dtypes:` declarations, load casting, write checks, and typed writers. Undeclared columns keep the CIP-0023 default. Reconcile with parquet's existing output `dtypes` list.

## Acceptance Criteria

- [x] Interfaces without `dtypes:` match CIP-0023 frames
- [x] Declared types cast on load and reject invalid writes with named errors
- [x] `get_value` returns `None` for missing typed cells
- [x] Parquet writes honour declarations
- [x] Existing parquet `dtypes: [{field, type}]` lists still work or migrate explicitly

## Related

- CIP: 0024

## Progress Updates

### 2026-12-26

Task created after CIP-0024 acceptance.

### 2026-12-26 (implementation)

CIP-0024 implemented and verified (1972 passed, 1 skipped). Closed and compressed. Task marked Completed. Referia pilot remains follow-on.

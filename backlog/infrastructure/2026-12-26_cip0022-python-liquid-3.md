---
id: "2026-12-26_cip0022-python-liquid-3"
title: "Migrate to python-liquid 3 and floor Python at 3.12"
status: "Completed"
priority: "High"
created: "2026-12-26"
last_updated: "2026-12-26"
category: "infrastructure"
related_cips: ["0022"]
owner: "lawrennd"
dependencies: ["2026-12-26_cip0030-decompose-io-data-facades"]
tags:
- backlog
- cip0022
- liquid
---

# Task: Migrate to python-liquid 3 and floor Python at 3.12

## Description

Implement CIP-0022 after CIP-0030: rewrite the Liquid embedding for python-liquid 3, raise the Python floor to 3.12, and drop the `python-liquid>=2,<3` pin.

## Acceptance Criteria

- [x] `from lynguine.util.liquid` imports under Liquid 3
- [x] CIP-0016 demand-driven mapping tests stay green
- [x] `requires-python` is `>=3.12,<4.0`
- [x] CI matrix drops 3.11
- [x] Release notes record the breaking floor

## Implementation Notes

Keep public helper signatures stable where thin kwargs wrappers can build a mapping for Liquid 3 `render(mapping)`.

## Related

- CIP: 0022

## Progress Updates

### 2026-12-26

Task created after CIP-0022 acceptance.

### 2026-12-26 (implementation)

CIP-0022 implemented and verified on Python 3.12 (1959 passed, 1 skipped; Sphinx `-W` clean). Closed and compressed. Task marked Completed.

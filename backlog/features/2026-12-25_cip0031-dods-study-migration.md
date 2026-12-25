---
id: "2026-12-25_cip0031-dods-study-migration"
title: "Migrate dods-ai-dialogue stages 06–09 to store_args"
status: "Proposed"
priority: "Medium"
created: "2026-12-25"
last_updated: "2026-12-25"
category: "features"
related_cips: ["0031"]
owner: "Neil D. Lawrence"
dependencies: ["2026-12-25_cip0031-store-args-wiring"]
tags:
- backlog
- features
- compute
- downstream
---

# Task: Migrate dods-ai-dialogue stages to store_args

> **Note**: Implements CIP-0031 (`store_args`), downstream validation step.
> The changes land in the `dods-ai-dialogue` study, not in lynguine.

## Description

Once lynguine with `store_args` is released or installed editable, add
`store_args` to the stages that broke when referia CIP-0028 removed the
bound wrappers:

| Stage | Function | `store_args` |
|-------|----------|--------------|
| `06_compare` | `run_format_share_compare` | `kinds` from `phrases` |
| `07_part_b` | `run_basis_share_compare` | `bases`, `formats`, `doc_ids` from `grounds` |
| `08_questions` | `run_question_type_stress` | `contexts`, `formats` from `chunks` |
| `09_validate` | `run_wordlist_floor` | `quotes`, `groups`, `doc_ids` from `phrases`; `bases` from `grounds` with `align: phrases` |

Each stage must declare the stores it reads as top-level keys.

## Acceptance Criteria

- [ ] All four stages load without error in the stage-load scan
- [ ] `07_part_b` no longer returns "No coded grounds"
- [ ] Outputs match the pre-CIP-0028 referia wrapper results on the same
      data (or differences are explained)

## Implementation Notes

Stays Proposed until lynguine with `store_args` is available to the study.
Anything the migration shows is missing from `store_args` goes back to
CIP-0031 before it is marked Implemented.

## Related

- CIP: 0031
- referia CIP-0028 (YAML surface restricted; wrappers removed)

## Progress Updates

### 2026-12-25

Task created with Proposed status.

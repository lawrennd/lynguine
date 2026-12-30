---
id: "2026-12-30_cip0044-document-policy"
title: "Explain compute policies, and what they do not cover"
status: "Proposed"
priority: "Medium"
created: "2026-12-30"
last_updated: "2026-12-30"
category: "documentation"
related_cips: ["0044"]
owner: "Neil Lawrence"
dependencies:
  - "2026-12-30_cip0044-policy-checks"
tags:
- backlog
- compute
- policy
---

# Task: Explain compute policies, and what they do not cover

## Description

Document compute policies in `docs/compute_framework.md` (CIP-0044, step 7).

## Acceptance Criteria

- [ ] It explains how to give a policy, the difference between `report` and `enforce`, and how to read a refusal
- [ ] It says what a pass does not cover: reading and writing data, earlier stages, Python code that calls functions directly, and code that avoids the check
- [ ] It says which of lynguine's own functions have claims, and what `enforce` does about any that do not
- [ ] Its example policy has been run
- [ ] It explains what someone must do when they add or change one of these functions

## Implementation Notes

- Do not describe a pass as showing that a whole study used no generative AI. It covers compute functions only.

## Related

- CIP: 0044

## Progress Updates

### 2026-12-30

Task created with Proposed status.

---
id: "0013"
title: "Plugins can register file-producing remote materialise types"
status: "Validated"
priority: "High"
created: "2026-12-26"
last_updated: "2026-12-26"
related_tenets:
- explicit-infrastructure
- flow-based-processing
stakeholders:
- Application developers who sync mail or other trees before a local read
- Plugin authors who must not add vendor syncers to lynguine core
tags:
- requirement
- access
- remote
- plugins
---

# REQ-0013: Plugins can register file-producing remote materialise types

> Requirements describe **WHAT** should be true (outcomes), not HOW to achieve it.

## Description

A flow can name a `remote.type` implemented outside lynguine core. When that
type is present, the access stage materialises a local artefact, then the
existing `type:` read runs. Unknown remote types fail clearly and name the
types that are available. Builtin remotes (`url`, `github`, `data_resources`)
stay in core. Live readers stay readers.

**Why this matters**: explicit infrastructure and flow-based processing
require fetch to be a named access step. Thin core requires vendor syncers
to live in plugins.

**Who benefits**: operators who already sync mail to Maildir; plugin authors.

## Acceptance Criteria

- [x] A plugin can register a new `remote.type` without editing lynguine core
- [x] `from_flow` materialises that remote before the local read
- [x] Builtin remote names cannot be overwritten by a plugin
- [x] An unknown `remote.type` raises and lists known names
- [x] Live reader types are not required to become remotes

## Notes

HOW: [CIP-0038](../cip/cip0038.md). First consumer: lynguine-maildir
`remote.type: offlineimap`.

## Progress Updates

### 2026-12-26
CIP-0038 verified and closed. Plugin registration, `from_flow`
materialise-before-read, reserved builtins, and unknown-type errors
hold. Live readers stay readers.

## References

- [REQ-0009](./req0009_config-driven-remote-access.md)
- [CIP-0009](../cip/cip0009.md)
- [CIP-0019](../cip/cip0019.md)

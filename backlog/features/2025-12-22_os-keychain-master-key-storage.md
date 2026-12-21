---
id: "2025-12-22_os-keychain-master-key-storage"
title: "OS keyring extra for the lynguine master key"
status: "Completed"
priority: "High"
created: "2025-12-22"
last_updated: "2026-10-30"
category: "features"
related_cips: ["0026"]
owner: "lawrennd"
dependencies: []
github_issue: ""
tags:
- backlog
- features
- security
- credentials
- keyring
---

# Task: OS keyring extra for the lynguine master key

> Backlog tasks execute CIPs. Design lives in [CIP-0026](../../cip/cip0026.md).

## Description

Promote the 2025-12-22 keychain idea into CIP-0026's unlock slice.

Add optional extra `lynguine[keychain]` (`keyring`). Resolve the encrypted-file master key with an explicit chain: constructor `master_key=`, then `LYNGUINE_MASTER_KEY`, then `keyring.get_password`. Default service/account `lynguine` / `master_key`, overridable via `LYNGUINE_KEYRING_SERVICE` and `LYNGUINE_KEYRING_ACCOUNT`. Attach `EncryptedFileCredentialProvider` when any step succeeds.

No platform-specific branches. Do not store IMAP/API/Google dicts in the OS store. Do not prompt. Do not invent a key.

## Acceptance Criteria

- [x] `keyring` is an optional extra named `keychain`, not a hard dependency
- [x] `_resolve_master_key` implements argument → env → keyring
- [x] Env wins over keyring when both are set
- [x] Default manager attaches encrypted files when the chain hits, skips when it misses (same as today if nothing is set)
- [x] Unit tests use a mock keyring backend; default CI does not talk to a real OS store
- [x] Missing `keyring` still allows env/argument unlock
- [x] Master key is never logged

## Implementation Notes

See CIP-0026 Detailed Description (master-key resolution, optional extra, logging). CLI for `master set` is a separate task (`2026-10-30_credentials-cli`). Persist-on-write is `2026-10-30_persist-set-credential-encrypted-files`.

## Related

- CIP: [0026](../../cip/cip0026.md)
- CIP-0005 (Closed): named this as a future enhancement
- Depends on nothing; CLI depends on this

## Progress Updates

### 2025-12-22

Task created as a CIP-0005 follow-on (master key in OS stores).

### 2026-10-30

Promoted under CIP-0026. Scope narrowed: master key only, `keyring` library, env-before-keyring, no macOS special case. Kitchen-sink items dropped from v1 (real Keychain in GitHub Actions, multiple named master keys, per-secret keyring provider).

Implemented: optional extra `lynguine[keychain]`, `_resolve_master_key`, default manager attaches encrypted files when any chain step hits. Tests mock keyring.

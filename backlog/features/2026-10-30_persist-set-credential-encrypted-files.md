---
id: "2026-10-30_persist-set-credential-encrypted-files"
title: "Persist set_credential to encrypted files"
status: "Completed"
priority: "High"
created: "2026-10-30"
last_updated: "2026-10-30"
category: "features"
related_cips: ["0026"]
owner: "lawrennd"
dependencies: []
tags:
- backlog
- features
- security
- credentials
---

# Task: Persist set_credential to encrypted files

> Executes [CIP-0026](../../cip/cip0026.md).

## Description

`CredentialManager.set_credential` without `provider_name` uses `self.providers[0]`. The default manager puts `EnvironmentCredentialProvider` first, so `set_credential` writes process-only env vars and never creates `~/.lynguine/credentials/*.cred`.

Change the write target to `EncryptedFileCredentialProvider` when it is attached. If it is not attached, raise and name the unlock methods. Do not fall through to env. Keep **reads** env-then-file so `LYNGUINE_CRED_*` still overlays in CI.

## Acceptance Criteria

- [x] Default `set_credential` writes an encrypted file that a new manager instance can `get_credential`
- [x] Default `set_credential` does not set `LYNGUINE_CRED_*`
- [x] Explicit `provider_name` can still write to the environment provider
- [x] Missing master key raises `CredentialError` (or subclass) with unlock instructions; no silent env store
- [x] Existing get order (env then file) unchanged
- [x] Tests cover persist, raise-if-unlocked, and explicit env write

## Implementation Notes

See CIP-0026 "Get vs set". Convenience `lynguine.security.set_credential` must follow the manager.

This unblocks the CLI (`2026-10-30_credentials-cli`) even before keyring lands, as long as `LYNGUINE_MASTER_KEY` is set.

## Related

- CIP: [0026](../../cip/cip0026.md)
- Sibling: `2025-12-22_os-keychain-master-key-storage`
- Sibling: `2026-10-30_credentials-cli`

## Progress Updates

### 2026-10-30

Task created with CIP-0026 (Proposed).

Implemented: `CredentialManager.set_credential` writes to
`EncryptedFileCredentialProvider` when attached; otherwise raises with
the three unlock methods. Env writes require `provider_name`.

---
id: "2026-10-30_credentials-cli"
title: "lynguine-cred CLI for master key and named credentials"
status: "Completed"
priority: "High"
created: "2026-10-30"
last_updated: "2026-10-30"
category: "features"
related_cips: ["0026"]
owner: "lawrennd"
dependencies:
- "2026-10-30_persist-set-credential-encrypted-files"
- "2025-12-22_os-keychain-master-key-storage"
tags:
- backlog
- features
- security
- credentials
- cli
---

# Task: lynguine-cred CLI for master key and named credentials

> Executes [CIP-0026](../../cip/cip0026.md).

## Description

Add a console script `lynguine-cred` (and `python -m lynguine.security`) so storing a master key or a named credential does not require a REPL.

```
lynguine-cred master set | status | delete
lynguine-cred set NAME [--type KIND] (--file path.json | --stdin)
lynguine-cred list
lynguine-cred get NAME [--show]
lynguine-cred delete NAME
```

`master *` talks to keyring only and never prints the key. Credential commands use CIP-0005; `set` must hit the encrypted-file write path. Default `get` prints metadata, not values.

Update the security user guide with a laptop setup: install `lynguine[keychain]`, `master set`, `set google_sheets_oauth --file …`, YAML `${credential:google_sheets_oauth}`.

## Acceptance Criteria

- [x] `lynguine-cred` is registered in `[project.scripts]`
- [x] `python -m lynguine.security` invokes the same CLI
- [x] `master set` uses getpass twice; mismatch exits non-zero
- [x] `master status` reports present/absent without printing the key
- [x] `set` with `--file` persists a dict retrievable by `get_credential` in a new process
- [x] `get` without `--show` does not print secret values
- [x] Missing keyring / master key / cryptography: non-zero exit and an actionable message
- [x] Docs page updated (`docs/security/USER_GUIDE.md` and the Sphinx security index if needed)
- [x] CLI tests via argv; getpass and keyring mocked

## Implementation Notes

Home: `lynguine/security/cli.py`. argparse. Call public security APIs; do not reimplement Fernet.

Depends on persist-on-write and the keyring extra. Can stub `master set` until keyring lands, but do not merge a CLI that writes only to env.

Out of scope: IMAP/Gmail/Docs subcommands, `--show` as default, reading other apps' keychain items.

## Related

- CIP: [0026](../../cip/cip0026.md)
- Depends on: `2026-10-30_persist-set-credential-encrypted-files`, `2025-12-22_os-keychain-master-key-storage`

## Progress Updates

### 2026-10-30

Task created with CIP-0026 (Proposed).

Implemented: `lynguine/security/cli.py`, console script `lynguine-cred`,
`python -m lynguine.security`. User guide laptop setup added.

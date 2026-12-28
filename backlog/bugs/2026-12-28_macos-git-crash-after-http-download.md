---
id: "2026-12-28_macos-git-crash-after-http-download"
title: "On macOS, Git crashes after an http:// download in the same process"
status: "Completed"
priority: "Medium"
created: "2026-12-28"
last_updated: "2026-12-28"
category: "bugs"
related_cips: ["0009"]
github_prs: [193]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- remote
- macos
---

# Bug: On macOS, Git crashes after an http:// download in the same process

## Description

A flow that materialises a `remote: {type: url}` item with an `http://` address, and
then a `remote: {type: github}` item, fails with `exit code(-11)` for both clone and pull.

`urllib` looks up the macOS proxy settings, then the host on port 80. After that, any fork
of the process crashes in Apple's Network framework before the new program starts.
GitPython always forks. An `https://` download did not cause it, but an `http://` address
that redirects to `https://` did.

The fix starts Git with `posix_spawn` on macOS, which does not run the code that crashes.

## Acceptance Criteria

- [x] Clone and pull work after an `http://` download on macOS
- [x] Other systems still run Git through GitPython unchanged
- [x] A test fails if Git is started by forking on macOS, without using the network

## Not covered

Other programs that lynguine starts with `subprocess` can still crash in this way. See
`2026-12-28_macos-other-programs-crash-after-http-download`.

## Related

- CoE: `coe/2026-12-28_macos-fork-crash-after-http-download.md`
- CIP-0009 (`remote:` materialise)

## Progress Updates

### 2026-12-28

Reproduced through `materialise` with a local repository: clone and pull failed on every
run after `http://example.com`, and worked after `https://example.com`, after a local
server, and with no download. Fixed, with a test.

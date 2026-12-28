---
id: "2026-12-28_macos-other-programs-crash-after-http-download"
title: "On macOS, other programs can crash after an http:// download"
status: "Proposed"
priority: "Low"
created: "2026-12-28"
last_updated: "2026-12-28"
category: "bugs"
related_cips: []
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- macos
---

# Bug: On macOS, other programs can crash after an http:// download

## Description

After an `http://` download with `urllib`, macOS can crash any fork of the process before
the new program starts. The `remote: {type: github}` fetch now avoids this, but other
calls to `subprocess` do not.

`get_git_version` in `lynguine/util/files.py` is one. It catches the failure and returns
an empty string, so the version is lost without an error. Checked on 2026-12-28: it
returned a commit hash before a download of `http://example.com/`, and `""` after it.
Nothing else in lynguine calls it, but it is public.

## Acceptance Criteria

- [ ] `get_git_version` works after an `http://` download on macOS
- [ ] A crash of Git is reported, not returned as an empty version
- [ ] Other uses of `subprocess` in lynguine are checked

## Related

- CoE: `coe/2026-12-28_macos-fork-crash-after-http-download.md`

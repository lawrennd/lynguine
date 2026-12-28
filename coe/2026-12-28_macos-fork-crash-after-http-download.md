---
id: "2026-12-28_macos-fork-crash-after-http-download"
title: "On macOS, Git crashes after an http:// download, and a test workaround hid the cause"
class: 1
owner: "Neil D. Lawrence"
status: "Analysed"
created: "2026-12-28"
last_updated: "2026-12-28"
incident_date: "2026-12-28"
spawned_cips: []
spawned_backlog:
  - "2026-12-28_macos-git-crash-after-http-download"
  - "2026-12-28_macos-other-programs-crash-after-http-download"
  - "2026-12-28_tests-without-network-or-reordering"
spawned_requirements: []
github_prs: [193]
tags:
  - coe
  - macos
  - remote
  - tests
---

# CoE: On macOS, Git crashes after an http:// download, and a test workaround hid the cause

> **Correction of Error** (CIP-0016). Blameless; the fixes live in the spawned backlog
> tasks, not here.

## Summary

On macOS, a flow that fetched a `remote: {type: url}` item from an `http://` address and
then a `remote: {type: github}` item failed with `exit code(-11)`. It was found on
2026-12-28 while testing other changes to the GitHub fetch. No failure in real use is
known. The same crash had affected the tests since at least August 2026. It was put down
to numpy and pandas being loaded, and avoided by running some tests first, so the fault in
lynguine was not seen. Git is now started in a way that avoids the crash. Follow-up tasks
cover other programs, and tests that use the network.

## Severity

**Class**: 1

**Blast radius**: macOS only. Any program started by forking, after an `http://` download
with `urllib` from another machine in the same process. Clone and pull were both affected.
Linux is not affected.

## Impact

- The flow stops with an error that names Git but not the cause. No data is damaged.
- `get_git_version` returns an empty string instead of a version, without an error.
- Tests that start programs crashed, depending on the order in which they ran.

## Timeline

- 2024-07-06 or earlier: `test_missing_dataset` makes a real request to `example.com`.
- 2026-08-19: server tests crash on macOS. `conftest.py` is changed to run them before the
  rest (4a83c0f), giving loaded numpy and pandas as the reason.
- 2026-11-08: CIP-0009 adds `remote:`, so one flow can fetch a URL and then a repository
  (497b91d).
- 2026-12-27: more tests that start programs are added to the ones run first (026cfe4).
- 2026-12-28: the crash is seen in plain Python, then reproduced through `materialise`,
  and fixed.

## Evidence / metrics

Three runs of each, on Python 3.12.8 and GitPython 3.2.1:

| Fetched first | Clone | Pull |
|---|---|---|
| nothing, or `http://127.0.0.1` | works | works |
| `https://example.com` | works | works |
| `http://example.com` | -11, every run | -11, every run |

The macOS crash report shows the fork stopping in Apple's Network framework
(`nw_settings_child_has_forked`), before Git starts.

With the reordering removed, `test_access_download.py`, `test_cip0041_lazy_imports.py` and
`test_access_io.py` were run in that order:

| Tests | Result |
|---|---|
| Before the fix | 24 failed, 238 passed |
| With the fix, and no real download in `test_missing_dataset` | 264 passed |

The full suite also passes without the reordering once both changes are made (2,346 passed,
2 skipped). Before them, running only `test_missing_dataset` and then one server test
crashed the server with -11, as in August.

## What happened

`urllib` looks up the macOS proxy settings, then the host on port 80. After that, macOS
runs code in every fork of the process that can crash. GitPython always forks, because it
sets a working directory.

## Incident questions

### Detection

1. **When did you learn there was impact?** 2026-12-28.
2. **How?** Git crashed in a new test that ran after `test_missing_dataset`.
3. **Halve time-to-detect?** Test a URL fetch followed by a real clone, and run some tests
   on macOS in CI. The CIP-0009 tests replaced Git with a mock.

### Diagnosis

4. **Underlying cause?** Code in macOS that is not safe after a fork.
5. **Internal activity underway?** Yes: other work on the GitHub fetch.
6. **Halve time-to-diagnose?** Read the macOS crash report. It names the framework, and
   would have ruled out numpy and pandas in August.

### Mitigation

7. **When restored?** 2026-12-28, in the fix.
8. **How does the owner know?** Clone and pull work after a real `http://` download, and a
   test fails if the macOS code starts Git by forking.
9. **How was mitigation chosen?** Skipping the proxy lookup also avoids the crash, but would
   stop downloads for anyone who relies on the macOS proxy settings.
10. **Halve time-to-mitigate?** Not a factor: the fix followed the diagnosis the same day.

## 5 Whys

1. **Why** did the clone fail? The fork that should have become Git crashed.
2. **Why** did it crash? An earlier `http://` download left the process in a state where
   macOS crashes its forks.
3. **Why** was this not known when `remote:` was added? Its tests used a mock for Git, and
   CI runs only on Linux.
4. **Why** did the crashes in August not reveal it? Running the affected tests first made
   them pass, and the stated cause was not tested.
5. **Why** did a download affect other tests? Nothing stops a test from using the network,
   so the real request in `test_missing_dataset` was not noticed.

**Root cause(s)**: starting Git by forking is not safe after an `http://` download on macOS.
It stayed hidden because a workaround was accepted without confirming the cause.

## Traceability artifacts missing or incorrect

- [x] Missing backlog task (DO) for the crashes in August
- [x] Other: the explanation in `conftest.py` is wrong
- [x] Other: no test of a URL fetch followed by a real clone

## Follow-up outputs

### Backlog tasks

- [x] Start Git safely on macOS. Owner: Neil D. Lawrence.
      `backlog/bugs/2026-12-28_macos-git-crash-after-http-download.md`
- [ ] Check other programs, starting with `get_git_version`. Owner: Neil D. Lawrence.
      `backlog/bugs/2026-12-28_macos-other-programs-crash-after-http-download.md`
- [ ] Stop tests using the network, and remove the reordering. Owner: Neil D. Lawrence.
      `backlog/infrastructure/2026-12-28_tests-without-network-or-reordering.md`

### Validation tripwires

- Regression: `test_materialise_github_clones_and_pulls` in
  `lynguine/tests/test_access_download.py`. It checks
  the macOS code for forks on every system, so Linux CI covers it too.

## Checklist

- [x] Severity class assigned
- [x] Single-threaded owner named
- [x] Summary written (stand-alone)
- [x] Impact documented
- [x] Timeline documented
- [x] Incident questions answered (Detect / Diagnose / Mitigate)
- [x] 5 Whys completed
- [x] Missing/incorrect traceability artifacts identified
- [x] Follow-up outputs listed with owners (and created)
- [x] CoE status updated to Analysed once outputs are created
- [ ] CoE status updated to Closed once outputs are implemented

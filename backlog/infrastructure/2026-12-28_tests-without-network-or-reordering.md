---
id: "2026-12-28_tests-without-network-or-reordering"
title: "Stop tests using the network, and remove the macOS test reordering"
status: "Proposed"
priority: "Low"
created: "2026-12-28"
last_updated: "2026-12-28"
category: "infrastructure"
related_cips: []
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- tests
- macos
---

# Task: Stop tests using the network, and remove the macOS test reordering

## Description

`lynguine/tests/conftest.py` runs some tests first, because starting a program later in
the run crashed on macOS. It says that loading numpy and pandas is the cause. The cause
was a real `http://` download in `test_missing_dataset`, which no longer happens.

The tests should fail if they try to reach another machine, so that this cannot return
unnoticed. The reordering should then not be needed.

CI runs only on Linux, so it cannot find faults that only affect macOS.

## Acceptance Criteria

- [ ] A test that tries to reach another machine fails with a clear message
- [ ] The reordering and its explanation are removed from `conftest.py`
- [ ] The full suite passes on macOS without it
- [ ] Decide whether CI should also run on macOS

## Related

- CoE: `coe/2026-12-28_macos-fork-crash-after-http-download.md`

---
id: "2026-12-24_directory-list-payload"
title: "Directory readers accept list-valued file payloads via payload_field"
status: "Completed"
priority: "High"
created: "2026-12-24"
last_updated: "2026-12-24"
category: "features"
related_cips: ["0036"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- feature
- access
- directory-reader
---

# Task: Directory readers accept list-valued file payloads via payload_field

## Description

Implement CIP-0036. Add `_wrap_list_payload` and a `payload_field` keyword
to `read_files`; read the option per source entry (then details) in
`read_directory` and thread it through the batch tuples. List payloads are
wrapped as `{payload_field: list}`; mappings are unchanged; other payloads,
and lists without the option, raise an error naming the file.

## Acceptance Criteria

- [x] List payload wrapped under `payload_field`; mapping unchanged
- [x] Mixed glob (list and mapping files) works
- [x] Missing option error names the file and the key to set
- [x] Scalar/null payload raises
- [x] Interaction with `fields` works (wrap first)
- [x] Flow test: directory of list files, exploded with CIP-0035 keys
- [x] Full suite green

## Related

- CIP: 0036
- mlresearch/authorsite CIP-0001, stage `01_papers`

## Progress Updates

### 2026-12-24
Created on the CIP work branch; implementation started.

Implemented with 7 tests; full suite 1717 passed, 1 skipped. The flow test
uses `explode_from_spec` on the directory read rather than a full Interface
flow; the authorsite `01_papers` stage is the end-to-end check.

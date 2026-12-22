---
id: "2026-12-22_form-fields-strategy-files-and-patterns"
title: "form_fields: application-owned strategy files and named regex patterns"
status: "Completed"
priority: "Medium"
created: "2026-12-22"
last_updated: "2026-12-22"
category: "features"
related_cips: ["0013"]
owner: "Neil D. Lawrence"
dependencies:
- "2026-10-18_document-form-fields-cam-panel-v1"
tags:
- backlog
- features
- access
- documents
- cip0013
- form-fields
---

# Task: form_fields — application-owned strategy files and named regex patterns

## Description

Two gaps surfaced while wiring the 2026-27 MPhil/PhD panel reviews.

1. **Corpus-specific strategies were packaged.** `cam_panel_application.v1.yml`
   shipped inside `lynguine/access/documents/strategies/`. That spec describes
   one institution's admissions form; it belongs with the application that
   reviews those PDFs, not in an infrastructure library.
2. **No way to add a one-off field from YAML.** The panel review needs
   "which scholarship scheme did the applicant tick" (matched by a regex over
   the PDF text). The options were to hardcode a new field in the engine (wrong
   layer, and it publishes a programme-specific concept) or to extract the full
   PDF text into a column and regex it in Liquid (heavy, duplicates the read).

## Acceptance Criteria

- [x] `strategy:` accepts `auto`, a registered id, or a path to a `*.yml` /
      `*.yaml` strategy file. The file is loaded with `load_strategy_yaml`,
      registered under its `id`, and re-loaded only when its mtime changes
      (`register_strategy_file`, `resolve_strategy_arg`).
- [x] Relative strategy paths resolve against the working directory (the
      review directory during a referia load), the same as `root:`.
- [x] `cam_panel_application.v1.yml` is no longer packaged. The synthetic panel
      tests use a test-only fixture `panel_application.fixture.v1`.
- [x] `form_fields` engine param `patterns` maps field name → regex string, or
      `{pattern, all, ignore_case}`. First capture group if present, else the
      whole match; `None` (or `[]` with `all`) when absent. Works for both the
      header/contact layout and `layout: labeled_kv`. Can be supplied in the
      strategy file or as a compute arg (flow overlay).
- [x] Clear `DocumentSegmentError` for invalid regex, malformed entries, and
      names that reuse built-in fields.
- [x] Tests cover file loading, mtime reload, missing file, patterns, errors,
      and that the panel spec is not packaged.

## Implementation Notes

- No path jail on strategy files: they are config, read with `safe_load`, and
  resolved the same way as other compute path args. Revisit if strategy files
  become user-uploadable in referia's web mode.
- File-based registration is global (a later `strategy: auto` can choose it).
- The default (non-`labeled_kv`) layout code in `form_fields.py` still carries
  Cambridge-shaped defaults (`MPhil|PhD in …` course regex, `(MT|LT|ET yyyy)`
  term parsing, `Family, Title Given` name line). Moving those defaults into
  strategy `params` would finish the separation; out of scope here.

## Related

- CIP: 0013
- Earlier task: `2026-10-18_document-form-fields-cam-panel-v1`

## Progress Updates

### 2026-12-22

Implemented and tested on `cip0027-named-flow-registry`. Panel strategy moved
to the application folder (`applications/panel/2026-27/forms/`).

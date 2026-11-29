---
id: "2026-11-29_writes-and-nested-conversion"
title: "Measure YAML writes; decide on CSafeDumper"
status: "Completed"
priority: "Low"
created: "2026-11-29"
last_updated: "2026-11-29"
category: "features"
related_cips: ["001D"]
owner: "Neil D. Lawrence"
dependencies: ["2026-11-29_csafeloader-yaml-reads"]
tags:
- backlog
- features
- performance
- yaml
- parquet
---

# Task: Measure YAML writes; decide on CSafeDumper

> **Note**: Implements CIP-001D (Faster store loading: C YAML loader and parquet column projection).

## Description

Resolve the CIP-001D open question on writes: is `CSafeDumper` output byte-identical to the current `safe_dump` settings, and how much faster is it. (The nested parquet conversion question moved to `2026-11-29_nested-parquet-conversion`.)

## Acceptance Criteria

- [x] Write timings and byte-comparison recorded
- [x] `CSafeDumper` adopted only if output is byte-identical
- [x] Decision recorded in this task and in CIP-001D

## Implementation Notes

Stores are committed and diffed, so any change in written formatting is a compatibility break.

## Related

- CIP: 001D

## Progress Updates

### 2026-11-29
Task created from accepted CIP-001D.

### 2026-11-29
Scope narrowed: nested parquet conversion split into its own task; priority lowered to Low. (Filename keeps the original slug so existing links stay valid.)

### 2026-11-29 — Decision: do not adopt CSafeDumper

Compared `LynguineSafeDumper` with a `CSafeDumper` subclass carrying the same
`multiline_str_representer`, on `sort_keys=False, allow_unicode=True`:

| Case | Identical? |
|---|---|
| quoting of yes/null/numeric strings, empty string, `#`, `:`, `- ` | yes |
| numbers (int, float, nan, inf, bigint, None, bool) | yes |
| long strings, nested lists/dicts, empty containers | yes |
| multiline string with trailing spaces | **no** (C quotes it) |
| string containing a tab and newline | **no** (C quotes it) |
| non-BMP characters (emoji) | **no** (C escapes as `\U0001F600`) |

Cause: `LynguineSafeDumper` overrides the Python emitter's
`choose_scalar_style`; libyaml's C emitter does not call that hook, so block
style and unicode handling differ.

Speed: 3,000 records with 50-float vectors and a multiline string, 1.47 s
(Python) vs 0.41 s (C), about 3.6x.

Writes are neither the profiled bottleneck nor free of compatibility risk
(stores are committed and diffed), so the Python dumper stays. Revisit only if
write time shows up in a profile, and then by making the C path reproduce the
two differing cases, not by accepting a format change.

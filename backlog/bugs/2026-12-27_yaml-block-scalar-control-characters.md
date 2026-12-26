---
id: "2026-12-27_yaml-block-scalar-control-characters"
title: "LynguineSafeDumper writes unloadable YAML when a multiline string contains a control character"
status: "Completed"
priority: "High"
created: "2026-12-27"
last_updated: "2026-12-27"
category: "bugs"
related_cips: []
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- bug
- yaml
- access
- io
- lynguine-safe-dumper
---

# Bug: LynguineSafeDumper writes unloadable YAML when a multiline string contains a control character

## Description

`multiline_str_representer` in `lynguine/access/_yaml_markdown.py` forces
literal block style whenever a string contains a newline:

```python
def multiline_str_representer(dumper, data):
    if '\n' in data:
        return dumper.represent_scalar('tag:yaml.org,2002:str', data, style='|')
    return dumper.represent_scalar('tag:yaml.org,2002:str', data)
```

`write_yaml_file` dumps through `LynguineSafeDumper` with that representer.
YAML block scalars cannot carry most control characters raw. A single-line
string with `U+0008` still round-trips, because the representer leaves the
style unset and PyYAML quotes it as `"hello\bworld"`. The same character
inside a multiline string is written as:

```yaml
t: |-
  Question: hi
  Answer: hello<U+0008>world
```

Reload then fails with `ReaderError: unacceptable character #x0008`. The
same failure occurs for DEL, NUL, CR, and C1 controls inside a multiline
string. Default `yaml.safe_dump` quotes those strings and round-trips them.

This was found while loading `dods-anthropic-interviews` `_data/corpus/chunks.yml`.
The interview `text` field is multiline (`Question: …\nAnswer: …`). Two
interviews contain `U+0008`, so Save wrote eight raw `0x08` bytes into
`chunks.yml` and into `_chunk_cache.yml.gz`. `read_yaml_file` then logged
the YAML error and returned `{}`, which left the next stage with a one-row
empty frame. A refresh of the chunk stage would write the same unloadable
files while the dumper still forces `|`.

Ordinary multiline text, tabs with newlines, NBSP, and U+2028 currently dump
as block scalars and reload. PyYAML `allow_block` is also false for those
cases, so that flag is too conservative as the gate. The gate should be
whether every character can appear raw in a YAML block scalar.

## Acceptance Criteria

- [x] `write_yaml_file` / `LynguineSafeDumper` round-trips a multiline string
      that contains `U+0008`, DEL, NUL, CR, or a C1 control
- [x] The reloaded value equals the original string, including the control
      character
- [x] Clean multiline text still uses `|` or `|-` block scalar style
- [x] Tabs, trailing spaces, NBSP, and U+2028 in multiline text still dump as
      they do today and still round-trip
- [x] A single-line string with `U+0008` still round-trips through the quoted
      escaped form
- [x] Regression tests in `lynguine/tests/test_access_io.py` fail on the
      current dumper and pass after the fix
- [x] Existing YAML I/O tests, including
      `test_write_yaml_file_multiline_strings` and
      `test_write_yaml_file_special_characters`, still pass

## Implementation Notes

Keep block style for multiline strings whose characters are legal raw in a
YAML stream. When a multiline string contains a character the stream cannot
carry raw, force double-quoted style so PyYAML escapes it. Leaving the
style unset is not enough: PyYAML may emit NEL (`U+0085`) in single quotes,
and reload then treats NEL as a line break.

Legal raw in a block scalar means: newline and tab are allowed; other C0
controls, DEL, CR, and C1 controls (`U+0080`–`U+009F`) are not. Those
strings then take the quoted path.

`LynguineSafeDumper.choose_scalar_style` already keeps `|` only when the
representer requested it, so changing `multiline_str_representer` is enough.

Preserve the original characters in the store. Quoted YAML still reloads to
the same string. Stripping control characters on write would change the
stored text.

Making `read_yaml_file` raise on a YAML error, instead of returning `{}`, is
a separate contract change. `test_read_yaml_file_malformed_returns_empty_mapping`
currently expects the empty mapping. That hardening can follow once writes
round-trip.

## Related

- Feature: `backlog/features/2025-12-25_yaml-block-scalars.md`
- Tests: `lynguine/tests/test_access_io.py::test_write_yaml_file_multiline_strings`,
  `test_write_yaml_file_special_characters`
- Code: `lynguine/access/_yaml_markdown.py` (`multiline_str_representer`,
  `LynguineSafeDumper`, `write_yaml_file`)
- Tenet: explicit infrastructure — a written store must be loadable

## Progress Updates

### 2026-12-27

Task created with Proposed status after diagnosing unloadable `chunks.yml`
output from `dods-anthropic-interviews`. The dump path forces `|` on every
multiline string, including those that contain YAML-illegal control
characters.

Started implementation on branch `bug-yaml-block-scalar-control-characters`.
Multiline strings keep `|` only when every character is legal raw in a YAML
block scalar. Otherwise the representer forces double-quoted style so
controls, including NEL, round-trip. Leaving the style unset is not enough
for NEL: PyYAML may emit it in single quotes, and reload then treats NEL as
a line break.

Implementation complete. `lynguine/tests/test_access_io.py` (182 tests)
passed, including the new control-character round-trip cases.

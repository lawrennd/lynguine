---
id: "2026-12-21_yaml-prep-sha256-dtype-parse"
title: "YAML save fails when a value is a sha256 starting with 08 (pandas 3 dtype parse)"
class: 1
owner: "Neil D. Lawrence"
status: "Analysed"
created: "2026-12-21"
last_updated: "2026-12-21"
incident_date: "2026-12-21"
spawned_cips: []
spawned_backlog:
  - "2026-12-21_yaml-prep-string-parsed-as-dtype"
spawned_requirements: []
tags:
  - coe
  - yaml
  - pandas3
  - environment-drift
---

# CoE: YAML save fails when a value is a sha256 starting with 08

> **Correction of Error** (CIP-0016). Blameless; the fix lives in the spawned
> backlog task, not here. Kept short: single-function defect with a small
> environment-drift component.

## Summary

On 2026-12-21 a referia Save of fetched file records failed. One record's
sha256 began with `08`. `lynguine.access.io.yaml_prep` passes every value to
`pd.api.types.is_datetime64_dtype`. Under pandas 3.0.3 that call gives the
string to numpy as a dtype specification, and `"08…"` raises `SyntaxError`
(leading-zero integer literal), which aborts the whole write. Fetched values
existed only in memory, so the Save was lost until restarted. lynguine pins
`pandas<3`, but the `py311` environment running the server had pandas 3.0.3:
its installed lynguine metadata predates the pin, so pip never enforced it.
Mitigation: skip `str`/`bytes` values in `yaml_prep`, with regression tests
that fail without the fix under pandas 3. The environment realignment is left
as an owner decision.

## Severity

**Class**: 1

**Blast radius**: Any YAML write through `yaml_prep` (`write_yaml_file`,
YAML directories, meta files) in an environment with pandas 3, where some
string value looks like a malformed numeric literal (e.g. a leading `0`
followed by digits). Content hashes make this roughly a 1-in-16 event per
value. No data written to disk was corrupted; the write simply failed.

## Impact

Operator Save in referia failed after a successful fetch. Fetched values had
to be re-fetched after the server restart (cheap, because files already on
disk report as present). Time was spent confirming the failure was not in the
fetch stage.

## Timeline

- 2026-11-08 — `pyproject.toml` gains `pandas>=2.3.0,<3` (CIP-001B, uv
  migration). The `py311` env is not reinstalled, so its lynguine metadata
  still says `pandas` unpinned.
- Later — pandas 3.0.3 arrives in `py311` (the installing command was not traced).
- 2026-12-21 — Save fails with `SyntaxError` on a sha256 starting `08`;
  traced to `yaml_prep`. Local patch applied; server restarted.
- 2026-12-21 — Fix and regression tests committed on
  `bug-yaml-prep-string-dtype-parse`; this CoE written.

## Evidence / metrics

`is_datetime64_dtype("08f3a9")` by environment:

| Environment | pandas | numpy | Result |
|---|---|---|---|
| `.venv` | 2.3.3 | 2.4.6 | `False` |
| conda `py313` | 2.2.2 | 1.26.4 | `False` |
| conda `py311` (server) | 3.0.3 | 2.4.6 | `SyntaxError` |

`importlib.metadata.requires('lynguine')` in `py311` lists `pandas` with no
version bound.

## What happened

`yaml_prep` asked a dtype-introspection function whether an arbitrary value
was a datetime dtype. For strings, pandas 3 treats the value as a dtype name
and numpy evaluates it; a hash beginning `08` is not valid Python and raises.

## Incident questions

### Detection

1. **When did you learn there was impact?** — 2026-12-21, on Save.
2. **How?** — Save error in the referia UI and server log traceback.
3. **Halve time-to-detect?** — Run the test suite against the newest pandas
   in CI (allowed-failure job) so upstream behaviour changes show up before
   an environment picks them up.

### Diagnosis

4. **Underlying cause?** — Type-unsafe use of `is_datetime64_dtype` on
   scalar values, exposed by pandas 3 in an environment that should have been
   on pandas 2.
5. **Internal activity underway?** — Yes: referia fetch/save work, with
   lynguine on branch `cip0014-pack-explode`.
6. **Halve time-to-diagnose?** — The traceback pointed at `yaml_prep`
   directly; checking `pandas.__version__` against the pin first would have
   surfaced the drift immediately.

### Mitigation

7. **When restored?** — 2026-12-21, after patching and restarting the server.
8. **How does the owner know?** — Save succeeds; regression tests pass under
   pandas 2.3 and 3.0.
9. **How was mitigation chosen?** — The datetime check only matters for
   non-string values, so skipping strings is exact, not a workaround.
10. **Halve time-to-mitigate?** — Keep the regression test; keep the server
    environment consistent with the package pin.

## 5 Whys

1. **Why** did Save fail? — `yaml_prep` raised `SyntaxError` on a sha256.
2. **Why** did it raise? — pandas 3 parses a string argument to
   `is_datetime64_dtype` as a dtype spec, and `"08…"` is not a valid literal.
3. **Why** was a string passed to a dtype check? — `yaml_prep` checked every
   value without first filtering by type; under pandas 2 this was harmless.
4. **Why** was pandas 3 present despite `<3`? — The `py311` install of
   lynguine predates the pin, so nothing enforced it when pandas was upgraded.
5. **Why** was neither caught? — No test writes a string that looks like a
   malformed number, and CI only runs the pinned pandas.

**Root cause(s)**: `yaml_prep` relied on a dtype-introspection call being
safe for arbitrary scalars, and the server environment had drifted past the
declared pandas range, exposing that assumption.

## Traceability artifacts missing or incorrect

- [x] Missing backlog task (DO) — until this CoE
- [x] Other: no test with hash-like string values in YAML writes
- [x] Other: local environment drift from the declared dependency range

## Follow-up outputs

### Backlog tasks

- [x] Skip strings in `yaml_prep`; add regression tests — owner:
      Neil D. Lawrence —
      `backlog/bugs/2026-12-21_yaml-prep-string-parsed-as-dtype.md`

### Environment (owner decision, no task file)

- [ ] Realign `py311` with the pin (`pip install -e .` from lynguine, which
      would move pandas back to 2.x) or decide to support pandas 3 and relax
      the pin under a CIP. Referia does not pin pandas, so check it first.
      — owner: Neil D. Lawrence

### Validation tripwires

- Regression: `test_yaml_prep_leading_zero_hex_string_survives` and
  `test_write_yaml_file_leading_zero_hex_string` in
  `lynguine/tests/test_access_io.py`.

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

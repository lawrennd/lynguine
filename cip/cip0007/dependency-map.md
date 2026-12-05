---
created: "2026-12-05"
last_updated: "2026-12-05"
related_cips: ["0007", "0011"]
---

# CIP-0007 Phase 1 — dependency map

Access / assess / compute / util coupling as of Phase 1 prep. Goal: keep
`lynguine.assess.compute.Compute` as the default engine, make selection
**explicit** (injection, `compute_cls`, or `compute_profile` via
`assess/select.py` — Phase 3), and avoid new circular imports.

## Layer roles

| Layer | Role | Package home |
|-------|------|--------------|
| `access/` | Load, join, write stores; thin row finalize | lynguine (always) |
| `assess/compute.py` | Base compute engine + access-level registry | lynguine (engine stays) |
| `assess/data.py` | `CustomDataFrame` / flow orchestration | lynguine |
| `util/` | Shared helpers (dataframe, text, liquid, paths helpers) | lynguine |
| Assessment components | Verified registry bodies | vongole (Phase 2+) |
| Review-domain compute | App-only / intermediate | referia |

## Cross-layer imports (production code)

### access → assess (coupling under DI)

| From | To | Notes |
|------|-----|--------|
| `access/io.py` `finalize_data` | `assess.select.resolve_compute_cls` | **Lazy** when `compute=` omitted and interface has `compute` (Phase 1+3). Injected engines skip the import. |

No other `access/` module imports `assess` at module load time after Phase 1.

### assess → access / util

| From | To | Notes |
|------|-----|--------|
| `assess/data.py` | `access` (io helpers, download, io_types) | Expected: assess orchestrates access |
| `assess/data.py` | `assess.select` / `assess.compute` | Default via `resolve_compute_cls`; overridable via `compute` / `compute_cls` / `compute_profile` |
| `assess/select.py` | `assess.compute.Compute`; optional `vongole` | Explicit profile selection only (Phase 3) |
| `assess/compute.py` | `util.text`, `util.misc`, `util.liquid` | Access-level helpers |
| `assess/compute.py` | `access.documents.segment` | Document segmentation for compute args |
| `assess/compute.py` | `assess.select.missing_component_hint` | Actionable unknown-fn errors (lazy) |

### util → access (watch list)

| From | To | Notes |
|------|-----|--------|
| `util/misc.py` | `access.paths.confine_configured_path` | Lazy / local import inside helper |
| `util/yaml.py` | `access.io` | Util helper that reuses access IO — keep out of assess→util→assess cycles |

`util/text.py`, `util/dataframe.py`, `util/liquid.py`, `util/redact.py` do **not** import assess.

## Circular-dependency status

- No `access` ↔ `assess` import cycle at import time after lazy `finalize_data` import.
- `assess.data` → `assess.compute` is one-way; compute does not import `CustomDataFrame` at module top level for construction of the engine.
- `util` must not grow new `assess` imports (would recreate access→assess→util→assess risk).

## Injection / selection points (Phase 1 + 3)

```text
CustomDataFrame.from_flow(interface, compute=None, compute_cls=None, compute_profile=None)
CustomDataFrame.compute_from_flow(interface, compute=None, compute_cls=None, compute_profile=None)
CustomDataFrame(..., compute=Compute | dict | Interface)
access.io.finalize_data(df, interface, compute=None)
# interface may carry compute_profile: access | restricted | unrestricted
```

Default when omitted: `lynguine.assess.compute.Compute` (`access` profile).
`restricted` / `unrestricted` require installed vongole (`lynguine[assess]`,
pin `vongole>=0.1.0a3` on PyPI as of 2026-12-05).
Apps may still inject `vongole.Compute` (or subclass) via `compute` /
`compute_cls`. No “try vongole, fall back to lynguine” import logic.

## CIP-0011 gate

CIP-0011 (honest three-phase compute) is **Closed** (2026-12-05). Phase 1
assumes `run_pipeline` / thin access finalize as landed. No contract revision
required for Phase 1 DI.

## referia touchpoints (downstream, not changed here)

- referia `Compute` subclasses / registrations remain the app layer.
- After Phase 3–4 selection work, referia should inject vongole (or
  `lynguine[assess]` profile) rather than relying on ambient imports.

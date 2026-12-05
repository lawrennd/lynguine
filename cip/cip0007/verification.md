---
created: "2026-12-05"
last_updated: "2026-12-05"
related_cips: ["0007"]
related_backlog: ["2026-12-05_vongole-verification-tempering-sketch"]
status: draft
---

# CIP-0007 verification: tempering toward verified-source components

Design note for vongole admission (`register_component`). **Draft** — Phase 0 output of backlog task `2026-12-05_vongole-verification-tempering-sketch`. No verification engine is implemented by this note.

## Intent

Verification **tightens over time**. Formal checks come into force as LLM code generation makes them practical (expected over roughly the next 18 months). The destination is that components are **generated from verified source** — not necessarily Python — and wrapped for the lynguine/vongole runtime. Today's gates (contracts, property tests, static checks, differential testing) are **intermediate stages** on that path, not a permanent bureaucracy.

"Lean verification" in CIP-0007 means *formal verification that accompanies every component without heavy ceremony*. It does not commit to a particular prover (Lean, Dafny, Verus, Coq/Rocq, F\*, …); that choice is deferred and may differ by component.

The design consequence: **the spec is the stable part; evidence and implementation are replaceable.** Everything registered now must be shaped so that a later, stronger check — or a verified implementation in another language — can slot in without re-specifying the component or changing the YAML that calls it.

## Registry entry model

A registered component separates **identity**, **spec**, **implementations** and **evidence**.

| Part | Contents | Changes when… |
|------|----------|---------------|
| Identity | `name` (YAML-callable), owning package | Never (renames go through alias + retirement) |
| Spec | Boundary-typed signature per argument mode; effect class; preconditions / postconditions; executable properties; required optional-extra (e.g. `vongole[nlp]`) | The method itself changes → new spec version |
| Implementation(s) | Kind (see below); source reference; content hash; provenance (who steered the design, who/what authored the body — human or model id) | A body is regenerated or replaced; same spec |
| Evidence | Records of `(level, gate id, gate version, date, artefact)` per implementation | A gate is run, re-run or newly introduced |

Implementation kinds:

| Kind | Meaning | Typical stage |
|------|---------|---------------|
| `python` | Hand- or LLM-written Python body | Today; also kept as reference/oracle later |
| `generated-python` | Python emitted from verified source (e.g. Dafny → Python) | Early verified route; no native build |
| `wrapped-native` | Compiled from verified source (e.g. Lean 4 → C, Verus/Rust, extracted OCaml) behind the shared boundary layer | Destination for the pure core |

A component may hold **more than one implementation at once**. The Python reference stays as the oracle while a verified implementation is differential-tested against it; the runtime selects the highest-evidence implementation that is installed, falling back to Python. Swapping implementations under the same spec bumps the implementation version, not the component identity, so YAML configs and DODS studies are unaffected.

Name collisions are rejected at admission: no silent shadowing between lynguine, vongole and app registries (today `split_paragraph_units` is registered in both lynguine and referia; `liquid` duplicates `render_liquid`).

## Effect classes

One purity rule cannot admit the seed. Each spec declares an effect class; what counts as evidence depends on it, and formal verification is only expected to reach the first three.

| Class | Meaning | Seed examples | Evidence notes |
|-------|---------|---------------|----------------|
| `pure` | Output determined by inputs | `word_count`, `max`, `cosine_ground_cost` | Full ladder up to L4 |
| `pure-seeded` | Randomness only via an explicit `seed` argument | `run_analysis_multiverse`, k-means / MPPCA fits | Properties hold for all seeds; determinism given seed is itself a property |
| `state-passing` | Prior state arrives as declared input fields and new state leaves as declared outputs; nothing retained | `subject_grain_*` (pending proposals, undo snapshots) | Treated as `pure` over the state fields; state schema is part of the spec |
| `read-io` | Reads filesystem, interface or clock | `named_store_status`, `file_from_re`, `today` | Usually belongs in **lynguine access**, not vongole; if admitted, harness uses fixture stores |
| `external` | Network / LLM / non-deterministic service | `llm_*` | Never formally verified; evidence = schema checks on outputs + **recorded-response replay** in the harness + cost/timeout bounds |

Design rule: build components as a **pure core inside a thin effectful shell** so that as much as possible lands in the provable classes.

Admitted components may **not** use `"context": True` (receiving the `Compute` instance) or be bound methods of an app `Compute` subclass. Today 18 of referia's 97 registry entries are `self._…` methods and several are lambdas; these are re-expressed as free functions with declared inputs before admission.

## Evidence ladder

Evidence is recorded per implementation. Levels are cumulative.

| Level | Name | What it establishes | Tooling (indicative) |
|-------|------|---------------------|----------------------|
| L0 | Declared | Spec exists; signature, effect class and boundary types are machine-readable | Registry schema validation |
| L1 | Property-tested | Executable properties hold on generated inputs and on store-shaped fixtures in the restricted harness | Hypothesis; restricted-mode harness |
| L2 | Statically checked | Types, contracts and import allowlist hold without running | Strict pyright/mypy; `deal` / `icontract`; import allowlist; CrossHair symbolic execution where it terminates |
| L3 | Differential | A verified implementation agrees with the Python reference across the L1 property corpus and fixtures | Harness runs both implementations |
| L4 | Verified source | Implementation generated from source in which the spec's properties are proved; only the shared boundary layer is trusted unproved | Prover of choice + extraction/compilation + wrapper |

Executable properties written for L1 are deliberately the **bridge** to L4: each property is a theorem statement waiting for a prover. Writing them precisely now is the main investment that makes later formal verification cheap.

For numeric components the realistic L4 targets are **invariants** — responsibilities sum to one, distance matrices are symmetric with zero diagonal, shapes and index alignment, monotonicity — rather than floating-point accuracy. Verified languages often reason over reals or integers; specs must state which float behaviour is guaranteed so proofs and runtime describe the same thing.

## Gates: now, tightening, retiring

Gates are **versioned**. Each evidence record names the gate version that granted it, so the registry can be re-checked when gates tighten.

**Initial admission (Phase 2)**

- Required for all components: L0 + L1, import allowlist (from L2), effect class declared, no `context` / bound methods.
- `external` components: output schema + recorded-response replay fixture.
- Science-facing / DODS-stage components: human **spec sign-off** (see below).

**Tightening** — as each stronger check becomes practical:

1. Introduce it as optional evidence; record it where it passes.
2. **Back-fill**: run it over the whole registry; upgrade evidence in place (no component or implementation version change).
3. Raise the required minimum for a profile once coverage is high enough (see restricted mode below).

**Retiring** — an intermediate gate is dropped from the required set when a stronger level subsumes it for that effect class (e.g. L2 contract checks become redundant for components at L4). Retirement is recorded as a gate version change, so the trail stays auditable.

## Boundary types and the wrapper layer

The verified core is only as trustworthy as the code that marshals data into and out of it. If every component converts pandas/numpy objects its own way, L4 guarantees leak through hundreds of hand-written wrappers. So:

- Define a **small set of canonical boundary types**: scalars, strings, float/int vectors and matrices, lists, string-keyed records, and optional/nullable variants. Component specs are written in these types only.
- **One marshalling layer per type family**, shared by all components and all implementation kinds, tested once (and itself a candidate for verification).
- Components **do not receive DataFrames or the Compute object**. lynguine's argument resolution (`row_args`, `column_args`, `subseries_args`, …) is formalised as *the* conversion point from frames to boundary types, and the spec declares which argument modes a component supports.
- `wrapped-native` implementations are **optional per component**, shipped as platform wheels behind an extra; the Python implementation remains the fallback so vongole installs everywhere.

## Human role

A proof shows that code meets its spec; it does not show the spec is the right method. Consistent with "human steers design", human review **moves from reviewing code to signing off specs**. For science-facing components, spec sign-off stays required at every level; reviewing generated bodies becomes unnecessary as evidence levels rise.

## Restricted mode

Restricted mode (lynguine access compute + vongole-admitted components only; see `2026-12-05_restricted-referia-mode-definition`) is the harness environment and the eventual sole mode. It is parameterised by a **minimum evidence level per profile**, for example:

| Profile | Minimum (initial) | Minimum (tightened) |
|---------|-------------------|---------------------|
| default | L1 | L2 |
| science-facing / DODS study | L1 + spec sign-off | L3 → L4 for pure core |

A run records the component name, spec version, implementation version and evidence level of every component it used, so a study can state what verification its results rest on.

The harness lives in vongole and runs on plain lynguine frames and fixture stores, so vongole's own checks never depend on referia.

## Indicative registration API

Shape only; finalised in Phase 2.

```python
from vongole import register_component, Spec, Property

register_component(
    name="word_count",
    spec=Spec(
        inputs={"text": "str"},
        outputs="int",
        effect="pure",
        arg_modes=["row_args", "args"],
        properties=[
            Property("non_negative", lambda text, out: out >= 0),
            Property("empty_is_zero", lambda text, out: text.strip() != "" or out == 0),
        ],
    ),
    implementation=word_count,          # kind="python" inferred
    provenance={"design": "lawrennd", "body": "human"},
)
# A verified implementation can later be attached to the same spec:
# attach_implementation("word_count", kind="generated-python", source=..., ...)
```

## Not in scope now

- Choosing a prover or verified-source language.
- Implementing L2–L4 tooling beyond the import allowlist.
- Requiring any component above L1 at initial admission.

## Open questions

1. **Spec format**: Python objects (as above) vs a neutral declarative file (YAML/JSON schema + property expressions) that can be translated to a prover's language. Leaning: neutral format, with Python properties as the executable form.
2. **Where evidence lives**: alongside the registry in the vongole repo, or as signed artefacts per release.
3. **Recorded responses** for `external` components: storage format, refresh policy, and how they interact with the existing LLM cache.
4. **Composites**: study orchestrators (`run_*`) should become YAML/DODS compositions of admitted components rather than single opaque registrations; confirm before (1)→(2) re-admission.
5. **Inventory corrections**: several seed names (`file_from_re`, `files_from_re`, `get_url_file`, `convert_*`, `strptime`, `fromisoformat`, possibly `pdf_extract_text`) are `read-io` or type conversion — access compute by this CIP's own boundary — and should be re-bucketed to lynguine in `seed-inventory.md`.

# Compute Framework Documentation

## Overview

The compute framework in lynguine provides a powerful and flexible system for defining and executing data transformations and computations. It follows a declarative approach where computations are specified in YAML configuration files and executed through a function registry system.

## Architecture

### Core Components

The compute framework consists of the following key components:

1. **Compute Class** (`lynguine.assess.compute.Compute`): The main engine that processes compute specifications
2. **Function Registry**: A list of available compute functions with their signatures and default arguments
3. **Argument Resolution System**: Handles different types of arguments (direct, row, column, subseries, view, function, store)
4. **Three-Phase Processing**: Interface keys `precompute` / `compute` /
   `postcompute` dispatched by `run_pipeline` / `run_all` (CIP-0011)

### Live stack (Phase 5 end state)

| | |
|---|---|
| **YAML surface** | lynguine **access** ∪ **vongole-admitted** free functions only |
| **Engine** | `lynguine.Compute` binds a registry by composition (CIP-0021) |
| **referia** | App shell; default `compute_profile="restricted"` (CIP-001E / referia CIP-0028) |

Lynguine keeps the compute **engine** and thin **access** compute. Access
names include: `render_liquid`, `today`, `document_segment`,
`split_paragraph_units`, `audit_extract_anonymisation`, `extract_references`,
`extract_form_fields`, `extract_paper_frontmatter`.

**vongole** admits assessment seeds (`add`, `word_count`, `max`,
`llm_extract_phrases`, `segment_dialogue_units`, reconstruction runners, …)
with L0+L1 evidence
([verification model](https://github.com/lawrennd/lynguine/blob/main/cip/cip0007/verification.md)).
Do not treat doc examples that name `add` as proof that lynguine registers
arithmetic — those names resolve via vongole.

**Three-phase keys** (`precompute` / `compute` / `postcompute`) are stored on
`Compute` and dispatched by `run_pipeline` (focused index) or `run_all`
(every index; omit `interface` for the full pipeline). `Compute.run` is
**single-phase**: pass exactly one of those keys. Access `finalize_data`
stays thin — assess-only features (`column_args`, `subseries_args`, phase
keys under `input:`) raise (CIP-0011).

Configs that declare top-level `postcompute` / `precompute` run those phases
when you call `run_pipeline` / `run_all(data)` (or
`run_all(..., pre=, post=)`).

### Composition (CIP-0021)

```
vongole registry (components, Spec, Evidence)
        ▲
        │ package dependency / DI
lynguine.Compute(registry=…, policy=…)  →  referia.Compute (app shell)
        │
        ▼
lynguine store / access / CustomDataFrame
```

Access names register into vongole’s **access namespace** so shadowing is a
registry rule. Interim: `vongole[engine]` may still ship a thin
`vongole.Compute` subclass; the durable contract is lynguine engine +
composed registry.

### Restricted YAML and A / B / stay-C (CIP-001E, CIP-0020)

Under restricted mode, only access ∪ vongole-admitted names resolve; anything
else fails closed. `compute_profile="development"` (CIP-0025) further
composes operator-supplied vongole candidates. Pass `candidate_paths` and
`project_root` at engine construction; the interface cannot enable
`development` or set `candidate_paths`. Under `access`, `restricted`, and
`unrestricted`, requesting a candidate name raises the candidate-not-admitted
error. `Compute.candidates_used()` lists candidates that ran.

When a study Address button was dropped from YAML, restore
it by one of:

| Destination | Rule |
|-------------|------|
| **A — Access collapse** | Call the lynguine access name; drop dual wrappers |
| **B — Re-admit (C→B)** | Free function + L0/L1 in vongole; never `self._…` |
| **Stay C** | Python / notebook / study `scripts/` only (e.g. sequence / multiverse drivers) |

Example admitted YAML:

```yaml
compute:
  - function: multiply
    field: weighted
    row_args:
      a: score
      b: weight
  - function: gte
    field: passed
    row_args:
      value: weighted
    args:
      threshold: 10
```

**Explode on reload:** an output store may keep `explode:` in the interface
after a prior Save materialised the tall table. If the list field is already
absent, lynguine soft-skips explode on read (CIP-0020) so stages such as
DODS `01_chunk` reload without error.

## Compute Specification Format

### Basic Structure

Compute operations are defined in YAML configuration files using the following structure:

```yaml
compute:
  - function: function_name
    field: output_field_name
    args:
      arg1: value1
      arg2: value2
    refresh: boolean
```

### Key Fields

- **function**: The name of the function to execute (must be in the function registry)
- **field**: The column name(s) where results will be stored
  - Can be a single string for single-output functions
  - Can be a list for multi-output functions
  - Can be omitted for functions with no output (side effects only)
- **args**: Direct arguments passed as-is to the function
- **row_args**: Arguments extracted from the current row
- **column_args**: Arguments extracted from entire columns
- **subseries_args**: Arguments extracted from data subsets
- **view_args**: Arguments processed through liquid templates or formatters
- **function_args**: Arguments that are themselves functions
- **store_args**: Arguments read from a column of a declared top-level store (CIP-0031)
- **refresh**: Boolean indicating whether to recompute if value already exists (default: false)
- **arg_types**: Optional name→type map for CIP-001F argument coercion (overrides a subclass `resolve_arg_types` hook)
- **skip_if_inputs_unchanged** / **memo: inputs**: Opt into CIP-001F input-hash memoisation (session-local)

## Argument Types

Snippets below show **argument shapes**. Callable `function` names must appear in
the live registry of the `Compute` subclass you use (lynguine access names, or
referia / future vongole assessment names).

### 1. Direct Arguments (`args`)

Simple values passed directly to the function:

```yaml
compute:
  - function: extract_references
    field: references
    args:
      path: paper.pdf
```

### 2. Row Arguments (`row_args`)

Values extracted from the current row being processed:

```yaml
compute:
  - function: concat_strings
    field: full_name
    row_args:
      first: first_name
      last: last_name
```

### 3. Column Arguments (`column_args`)

Entire columns passed as arrays/series:

```yaml
compute:
  - function: calculate_mean
    field: avg_score
    column_args:
      values: scores
```

### 4. Subseries Arguments (`subseries_args`)

Subsets of data based on filtering criteria:

```yaml
compute:
  - function: sum_filtered
    field: dept_total
    subseries_args:
      values: amount
      filter_column: department
```

### 5. View Arguments (`view_args`)

Values processed through liquid templates or formatting:

```yaml
compute:
  - function: format_output
    field: formatted_text
    view_args:
      template: "{{ first_name }} {{ last_name }} - {{ department }}"
```

### 6. Function Arguments (`function_args`)

Arguments that are themselves compute functions:

```yaml
compute:
  - function: process_data
    field: result
    function_args:
      preprocessor: normalize_data
```

### 7. Store Arguments (`store_args`)

`store_args` reads a column of a **declared** top-level store — a
sibling key such as `phrases:` or `grounds:` next to `input:` and
`output:` — and passes it to the compute function as a list. The read is
read-only, happens at compute time through lynguine access, and stays
inside the interface directory. The focused frame is left unchanged.

Each entry maps a function argument name to a spec:

| Key | Required | Meaning |
|-----|----------|---------|
| `store` | yes | Name of a declared top-level interface key that is a single-file store (`type` and `filename`). Directory stores (`source`) are recognised and refused. `input`, `output` and `data` are rejected; use `row_args` / `column_args` for the focused frame. |
| `column` | yes | Column of that store. The store's `index` name is also accepted and yields the index values. |
| `align` | no | Name of another declared store with the same index name. Rows are reindexed to that store's index order; missing rows become `None`. |
| `default` | no | Value returned when the store file does not exist yet. Default: `[]`. |

```yaml
phrases:
  type: yaml
  filename: phrases.yml
  index: phrase_id

grounds:
  type: yaml
  filename: grounds.yml
  index: phrase_id

compute:
  - function: run_wordlist_floor
    field: [wordlist_rows, wordlist_md]
    store_args:
      quotes:  {store: phrases, column: quote}
      groups:  {store: phrases, column: format}
      doc_ids: {store: phrases, column: doc_id}
      bases:   {store: grounds, column: basis, align: phrases}
```

The resolved value is a Python `list` in the store's row order, or in the
`align` store's order. A missing store file is not an error: the argument
receives `default`. A missing *column* in an existing store raises
`ValueError`. Unknown store names raise `ValueError` listing the declared
stores. A path that would leave the interface directory raises
`PathEscapeError`.

Resolution order is later sources winning. `store_args` is applied after
`function_args` and before `column_args`, so `store_args` overrides
`function_args`, and `column_args` overrides `store_args`. When
`skip_if_inputs_unchanged` is set, the memo key includes each store's path
and `mtime`.

## The run date

A compute function in lynguine depends only on its input: its arguments, and the
contents of any files they name. It does not read the clock ([CIP-0044](https://github.com/lawrennd/lynguine/blob/main/cip/cip0044.md)).

A flow that needs the date is given one by the application:

```python
import datetime

data = CustomDataFrame.from_flow(interface, run_date=datetime.date(2026, 10, 1))
```

`Compute`, `Compute.from_flow` and `CustomDataFrame.compute_from_flow` take it too. It is
a `datetime.date`, without a time. lynguine never fills it in, so record it if you need
to repeat the run. If you call `read_data` directly, do so inside
`with lynguine.util.dates.run_scope(date):`.

The flow reads it as the constant `run_date`, which is text such as `2026-10-01`. In the main
computes, use `row_args`:

```yaml
compute:
  - function: render_liquid
    field: note
    args:
      template: "Checked on {{ day | date: '%d %B %Y' }}"
    row_args:
      day: run_date
```

In the `compute:` of an input store, use Liquid in `args`:

```yaml
input:
  compute:
    - function: render_liquid
      field: note
      args:
        template: "Read on {{ day }}"
        day: "{{ run_date }}"
```

A template sees only the function's arguments, so pass the date as an argument, as above.
Writing `{{ run_date }}` directly in `template` gives empty text.

- If the flow has its own constant called `run_date`, that is used instead.
- If the data has a column called `run_date`, `row_args` reads the column.
- If the flow uses `run_date` and the run has none, the flow does not load.

Two things still read the clock. They log a warning, and will stop working in a later
release:

- the function `today`, when the run has no date; and
- Liquid's `date` filter, for `"now"`, `"today"` and dates with a part missing, such as
  `5 March` or `10:30`. These can come from the data.

## Function Registry

### Structure

Each function in the registry is defined with:

```python
{
    "name": "function_name",
    "function": actual_function_object,
    "default_args": {"arg1": default_value},
    "docstr": "Function description",
    "context": False  # True if compute context is required
}
```

### Built-in Functions (lynguine) — live access compute

The base lynguine `Compute._compute_functions_list` currently registers **five**
functions (access / document path helpers, not assessment arithmetic):

- **render_liquid**: Render liquid templates with data context
- **today**: Deprecated. Use the constant `run_date` instead (see [The run date](#the-run-date))
- **document_segment**: Segment a PDF/DOCX into unit dicts (CIP-0013). See the getting-started page `document_segment`.
- **extract_references**: Extract bibliographic reference strings from a PDF
- **extract_form_fields**: Extract a structured form-fields record from a PDF

There is no lynguine-registered `add`, `multiply`, or similar arithmetic.

### Extended Functions (referia) — live assessment compute / vongole target

The referia Compute class adds (interim home until vongole; authoritative
classification: [cip/cip0007/seed-inventory.md](https://github.com/lawrennd/lynguine/blob/main/cip/cip0007/seed-inventory.md)):

#### Text Processing
- **word_count**: Count words in text
- **text_summarizer**: Generate text summaries
- **paragraph_split**: Split text into paragraphs
- **sentence_split**: Split text into sentences
- **named_entities**: Extract named entities from text

#### File Operations
- **file_from_re**: Find first file matching regex pattern
- **files_from_re**: Find all files matching regex pattern
- **pdf_extract_comments**: Extract comments from PDF files

#### Data Processing
- **liquid**: Render liquid templates
- **max**: Maximum value from list
- **len**: Length of list
- **sum**: Sum of values
- **map**: Apply function to list elements
- **add**, **subtract**, **multiply**: Scalar / element-wise arithmetic (referia interim; vongole target)
- **gte**, **lte**: Threshold compare for pass/fail fields (referia interim; vongole target)
- **matmul**, **dot**: Criteria×weights style products (referia interim; vongole target)
- **return_longest**: Return longest item in list
- **return_shortest**: Return shortest item in list

#### DataFrame Operations
- **addmonth**: Add month column from date field
- **addyear**: Add year column from date field
- **augmentmonth**: Augment with month based on date
- **augmentyear**: Augment with year based on date
- **ascending**: Sort in ascending order
- **descending**: Sort in descending order
- **columncontains**: Filter on column containing value
- **columnis**: Filter on column equality
- **convert_datetime**: Convert to datetime type
- **convert_int**: Convert to integer type
- **convert_string**: Convert to string type

#### Utility Functions
- **identity**: Return input unchanged (testing)
- **next_integer**: Add one to maximum value
- **most_recent_screen_shot**: Get most recent screenshot filename
- **histogram**: Create histogram visualization
- **get_url_file**: Download file from URL
- **remove_nan**: Remove NaN values from dictionary

## Three-Phase Processing

Interface YAML may declare three **engine** phases. They are stored on
`Compute._computes` and run by `run_pipeline` / `run_all` (CIP-0011).

Referia also has **review UI hooks** (`type: precompute` / `type: postcompute`
score items). Those are separate lists on the data frame and call
`Compute.run` with an explicit phase key — not the same as interface phase
keys below.

### 1. Precompute Phase

Operations executed before main compute phase. Typically used for:
- Data loading
- Initial transformations
- Setting up computed columns

```yaml
precompute:
  - function: load_data
    field: raw_data
    args:
      source: data.csv
```

### 2. Compute Phase

Main computational operations. These are executed for each row:

```yaml
compute:
  - function: word_count
    field: word_count
    row_args:
      text: review_text
```

### 3. Postcompute Phase

Operations executed after main compute phase. Typically used for:
- Aggregations (`column_args` write back to the focused row)
- Final transformations
- Cleanup

```yaml
postcompute:
  - function: calculate_statistics
    field: summary_stats
    column_args:
      values: scores
```

Access `finalize_data` (load-time nested `compute:`) does **not** accept
`precompute` / `postcompute` / `column_args` — those are assess-only.

## Execution Model

### run_pipeline() Method

Runs stored `precompute` → `compute` → `postcompute` on one record. By default
this is the **focused** one. Pass `index=` to name another without moving the focus:

```python
compute = Compute(interface)
data.set_index(data.index[0])
compute.run_pipeline(data)              # the focused record
compute.run_pipeline(data, index="r2")  # record r2; the focus stays where it is
```

### run_all() Method

Loops every index. Omit `interface` for the full stored pipeline; pass
`interface` for a compute-only batch; use `pre=` / `post=` for old referia
compat wrappers:

```python
compute = Compute(interface)
compute.run_all(data)                 # pre → compute → post per index
compute.run_all(data, interface)      # interface["compute"] only
compute.run_all(data, pre=True)       # stored pre + compute
compute.run_all(data, post=True)      # stored compute + post
```

`run_all` does not move the focus, so it does not run hooks that a subclass adds to
`set_index`. A compute on a series column uses each record's default entry (the last
one, unless a subclass overrides `_default_subindex`).

### run() Method

Single-phase runner for one record: the focused one, or the one given by `index=`.
Pass **exactly one** of `precompute`, `compute`, or `postcompute`:

```python
compute = Compute(interface)
data.set_index(data.index[0])
compute.run(data, {"compute": interface["compute"]})
compute.run(data, {"postcompute": interface["postcompute"]})
compute.run(data, {"compute": interface["compute"]}, index="r2")
```

For a series column, `selector=` names the column that tells a record's entries apart
and `subindex=` names the entry. A function that reads the frame itself, rather than
its arguments, can only run for the record in focus: naming another raises
`ValueError`.

### plan(), call() and apply() (CIP-0034)

`run()` is three steps per compute entry, and callers can drive the steps
themselves to batch slow calls:

- **`plan(data, compute)`** reads one record and returns a `ComputePlan`
  with fully resolved arguments. The record is the focused one unless `index=` is
  given (CIP-0040). It returns `None` when there is nothing to
  call: a soft-fill skip (outputs present, no `refresh`) or an input-memo hit.
- **`call(plan)`** runs the function and returns a `ComputeOutcome` holding
  either the value or the exception. It never reads or writes the frame.
- **`apply(data, plan, outcome)`** writes the outcome at `plan.index` (and, for a
  series, `plan.selector` and `plan.subindex`), wherever the focus is, and does not
  move the focus. Under
  `on_error: raise` a failed outcome re-raises; under `on_error: empty` it
  records a notice and stores `{}`, so `refresh: false` does not retry.

`plan` and `apply` touch the frame and must run on one thread. `call` may run
on a worker thread only when `plan.parallel_safe` is true. That flag is set
when the registry entry declares an `effect` in `POOLABLE_EFFECTS`, needs no
compute context, and the compute spec has no `function_args`.

| effect | pooled | reason |
|--------|--------|--------|
| `external` | yes | Latency is network or server wait; the call returns a value and does not touch the frame. |
| `read-io` | yes | Latency is a disk or remote read; same return-value shape. |
| `pure` | no | CPU-bound in Python, so the GIL gives no speed-up. |
| `pure-seeded` | no | Seeded random state must be consumed in a fixed order. |
| `state-passing` | no | Output depends on state threaded between calls. |
| undeclared | no | Functions are assumed unsafe until they declare an effect. |

Vongole emits `effect` on admitted and candidate entries, so its LLM functions
(`external`) and `histogram`, `named_store_status` and `segment_dialogue_units`
(`read-io`) are poolable. Lynguine's own access functions declare no effect
and stay serial.

```python
from concurrent.futures import ThreadPoolExecutor

plans = []
for index in data.index:
    data.set_index(index)
    plan = compute.plan(data, entry)
    if plan is not None:
        plans.append(plan)

pooled = [p for p in plans if p.parallel_safe]
with ThreadPoolExecutor(max_workers=8) as pool:
    pooled_outcomes = iter(list(pool.map(compute.call, pooled)))

for plan in plans:
    outcome = next(pooled_outcomes) if plan.parallel_safe else compute.call(plan)
    compute.apply(data, plan, outcome)
```

### run_onchange() Method

Runs computations triggered by cell changes (for reactive interfaces):

```python
compute.run_onchange(data, index=0, column='score')
```

## Refresh Behavior

By default (`refresh: false`), compute **soft-fills** target fields: it writes only when a value is considered missing. Existing values are left alone. This is the right pattern when an access/compute step *suggests* a value (for example PDF form extraction) and a human may later correct it in the same column.

A field is treated as missing when:

1. The output column does not exist yet, **or**
2. The current cell is **NaN / None** (`pandas`-style null via `isna`)

To force recomputation (overwrite whatever is there):

```yaml
compute:
  - function: expensive_operation
    field: result
    refresh: true  # Always recompute
```

### Soft fill (suggest if empty)

Typical review wiring — extract into the **same** columns the UI edits; do not set `refresh: true`:

```yaml
output:
  columns:
    - given
    - family
    - Candidate Email

compute:
  - function: extract_form_fields
    field: [given, family, Candidate Email]   # or flatten via a helper
    refresh: false                            # default: fill only if missing
    row_args:
      path: applicationPdf
    args:
      strategy: ../forms/my_application_form.v1.yml   # local strategy file
      root: ../files
      patterns:                                   # optional extra regex fields
        scheme: 'Scheme \(([^)]*)\)'              # first capture group, else None
```

`strategy` may be `auto`, a registered id, or a path to a strategy YAML file
(resolved against the working directory, i.e. the review directory during a
referia load). Corpus-specific form strategies live with the application, not
in lynguine. `patterns` adds one field per named regex over the full text;
names may not reuse built-in field names.

| Situation | What happens (`refresh: false`) |
|-----------|----------------------------------|
| First open, field null / absent | Compute writes the suggestion |
| User edited and saved a value | Compute does **not** overwrite |
| User wants PDF suggestion again | Use a PopulateButton / one-shot with `refresh: true` on that field |

See also CIP-0013 / backlog `2026-10-18_document-form-fields-cam-panel-v1` for Panel PDF → `form_fields`.

### Caveat: empty string is not “missing”

`refresh: false` uses **`isna` only**. A cell that holds an empty string `""` (or whitespace-only text, depending on dtype) is treated as **present**, so soft fill will **not** replace it.

| Cell value | Soft-filled? |
|------------|--------------|
| column absent | yes |
| `None` / `NaN` | yes |
| `""` (empty string) | **no** |
| `"salonee@…"` (user or prior fill) | **no** |

Implications:

- Prefer leaving untouched review fields as null/`NaN` until filled, not `""`, if you want soft fill to run.
- Clearing a widget to `""` may block later PDF suggestions until you refresh explicitly or clear to null.
- A future enhancement may treat blank strings as missing for soft fill; until then, callers and UIs should not rely on `""` meaning empty for compute skip logic.

Append/prepend `mode` always runs and concatenates; that is separate from soft fill replace semantics.

### Named multi-output (CIP-001F)

When `field` is a list:

- A **Mapping** / dataclass / namedtuple return assigns values **by name**
  (extra keys ignored; missing configured names error).
- A **tuple** / **list** return stays **positional** (legacy behaviour).
- A single-string `field` is unchanged (scalar return).

```yaml
compute:
  - function: subject_grain_seed_fit
    field: [responsibilities, topic_keys, topic_labels]
```

### Argument coercion (CIP-001F)

After arguments are resolved and before the callee runs, lynguine may coerce
values when types are declared:

1. Subclass hook `Compute.resolve_arg_types(fname) → Mapping[str, str] | None`
   (plain lynguine returns `None`; vongole may read a Spec registry).
2. Optional YAML `arg_types:` on the entry — **overrides** the hook per key.

Supported type names: `int`, `float`, `bool`, `str`, `matrix`/`array`,
`mapping`, `sequence`. Unknown types and empty/garbage scalars raise.
`mapping` / `sequence` require already-structured values (no JSON parse).

```yaml
compute:
  - function: subject_vq_fit
    field: cluster_ids
    args:
      n_vq: "16"
    arg_types:
      n_vq: int
```

### Input-hash memoisation (CIP-001F)

Soft fill asks “are outputs missing?”. Input memo asks “are **inputs**
unchanged since the last successful write for this index/entry?”.

Opt in with `skip_if_inputs_unchanged: true` or synonym `memo: inputs`.
The digest covers the function name plus resolved (and coerced) kwargs.
Storage is **session object-local** on the `Compute` instance — no user-schema
column in v1.

| Situation | Behaviour |
|-----------|-----------|
| Outputs missing | Always compute (then store digest) |
| Outputs present, inputs unchanged | Skip call |
| Outputs present, inputs changed | Recompute and overwrite |
| `refresh: true` | Always recompute (updates digest) |

```yaml
compute:
  - function: subject_grain_seed_fit
    field: [responsibilities, topic_keys]
    skip_if_inputs_unchanged: true
    row_args:
      embeddings: embedding
```

**Release note (CIP-001F):** Mapping/dataclass multi-output returns are now
valid when `field` is a list; optional `arg_types` / `resolve_arg_types`
coerce before call; optional input memo skips unchanged recompute within an
assess session.

## Complete Example

Assessment-oriented sketch using **vongole-admitted** names (`word_count`,
`sum`, …). These are not in lynguine’s access registry; they resolve through
the composed vongole registry under restricted mode (CIP-0007 / CIP-001E).

```yaml
# Configuration file example (referia today / vongole target)
compute:
  # Precomputation: prepare data
  precompute:
    - function: convert_datetime
      field: submission_date
      row_args:
        value: date_string
        format: "%Y-%m-%d"
  
  # Main computation: analyze each row
  compute:
    - function: word_count
      field: review_word_count
      row_args:
        text: review_text
    
    - function: named_entities
      field: entities
      row_args:
        text: review_text
    
    - function: text_summarizer
      field: summary
      row_args:
        text: review_text
      args:
        max_length: 150
    
    - function: liquid
      field: formatted_output
      view_args:
        template: "Review by {{ author }} on {{ submission_date }}: {{ summary }}"
  
  # Postcomputation: aggregate results
  postcompute:
    - function: sum
      field: total_word_count
      column_args:
        values: review_word_count
```

## Adding Custom Functions

### In lynguine

To add custom functions to the lynguine Compute class:

```python
class CustomCompute(lynguine.assess.compute.Compute):
    def _compute_functions_list(self):
        return super()._compute_functions_list() + [
            {
                "name": "my_custom_function",
                "function": my_function_impl,
                "default_args": {"param": "default_value"},
                "docstr": "Description of my function",
            }
        ]
```

### In referia

The referia Compute class already extends lynguine with many additional functions. To add more:

```python
# In referia/assess/compute.py
def _compute_functions_list(self):
    return super()._compute_functions_list() + [
        {
            "name": "new_function",
            "function": new_function_impl,
            "default_args": {},
            "docstr": "My new function",
        }
    ]
```

## Best Practices

1. **Use Appropriate Argument Types**: Choose the right argument type for your use case
   - Use `row_args` for row-by-row operations
   - Use `column_args` for operations on entire columns
   - Use `store_args` for a column of a declared sidecar store
   - Use `args` for static configuration values

2. **Leverage Default Arguments**: Define sensible defaults in the function registry

3. **Document Functions**: Always include a `docstr` in function registry entries

4. **Handle Missing Values**: Compute functions should gracefully handle NaN/None values

5. **Use Refresh Sparingly**: Only set `refresh: true` when necessary to avoid unnecessary computation

6. **Leverage Three-Phase Processing**: Use precompute/compute/postcompute appropriately for your workflow

7. **Consider Multi-Output Functions**: Use lists for `field` when functions return tuples

8. **Test Function Registration**: Ensure custom functions are properly registered before use

## Error Handling

The compute framework provides detailed error messages:

- **Function Not Found**: If a function name is missing from the registry
- **Invalid Column**: If a row_arg or column_arg references a non-existent column
- **Unknown Store**: If `store_args` names a store that is not declared, or names `input` / `output` / `data`
- **Directory Store**: If `store_args` names a directory store rather than a single-file store
- **Missing Store Column**: If the named store exists but lacks the requested column
- **Type Mismatch**: If multi-output functions fail to return tuples as expected

## Performance Considerations

1. **Minimize Refresh**: Only use `refresh: true` when absolutely necessary
2. **Batch Operations**: Use column_args for operations that can work on entire columns
3. **Cache Results**: The framework caches computed values by default
4. **Order Matters**: Place expensive operations later in the compute sequence when possible

## Integration with CustomDataFrame

The compute framework is designed to work seamlessly with `lynguine.assess.data.CustomDataFrame`:

```python
from lynguine.assess.data import CustomDataFrame
from lynguine.assess.compute import Compute
from lynguine.config.interface import Interface

# Load data
data = CustomDataFrame.from_csv("data.csv")

# Create compute instance
interface = Interface.from_file("config.yml")
compute = Compute(interface)

# Run three-phase pipeline on every index
compute.run_all(data)

# Access results
print(data["computed_field"])
```

## Liquid Template Support

The compute framework includes built-in support for Liquid templates
(python-liquid 3; Python >= 3.12).
When a template is rendered without an explicit kwargs mapping, lynguine
binds only the root identifiers the template names (CIP-0016).
`{{ store_status.output.path }}` fetches `store_status`, not packed
`embeddings` on the same row. `CustomDataFrame.mapping()` with no name
list still returns the full row for callers that asked for it.
`mapping(names=["store_status", "selected_doc"])` fetches a subset.
If identifier extraction fails, lynguine falls back to full `mapping()`
and logs a warning.

```yaml
compute:
  - function: liquid
    field: formatted_text
    view_args:
      template: |
        Name: {{ first_name }} {{ last_name }}
        Score: {{ score }}
        Grade: {% if score >= 90 %}A{% elsif score >= 80 %}B{% else %}C{% endif %}
```

Available Liquid filters:
- `url_escape`: URL encode strings
- `markdownify`: Convert to markdown
- `relative_url`: Generate relative URLs
- `absolute_url`: Generate absolute URLs
- `to_i`: Convert to integer

## Function Registry Reference

### Complete Function List

#### Base Functions (lynguine.assess.compute.Compute)

##### render_liquid
Render a liquid template with data context.

**Arguments:**
- `template` (str): The liquid template string
- Context variables available from data

**Returns:** Rendered string

**Example:**
```yaml
compute:
  - function: render_liquid
    field: formatted_output
    view_args:
      template: "{{ first_name }} {{ last_name }}"
```

##### today
**Deprecated.** Use the constant `run_date` instead (see [The run date](#the-run-date)).
Returns the run date as a formatted string. Without a run date it reads the clock and logs
a warning.

**Arguments:**
- `format` (str, default: "%Y-%m-%d"): Date format string

**Returns:** String representation of the date

#### Text Processing Functions (referia.assess.compute.Compute)

##### word_count
Count the number of words in text.

**Arguments:**
- `text` (str): Text to count words in

**Returns:** Integer word count

**Example:**
```yaml
compute:
  - function: word_count
    field: review_length
    row_args:
      text: review_text
```

##### text_summarizer
Generate a summary of the provided text using spaCy.

**Arguments:**
- `text` (str): Text to summarize
- `ratio` (float, optional): Compression ratio (0.0-1.0)

**Returns:** Summary string

**Example:**
```yaml
compute:
  - function: text_summarizer
    field: summary
    row_args:
      text: long_text
    args:
      ratio: 0.3
```

##### named_entities
Extract named entities from text using spaCy.

**Arguments:**
- `text` (str): Text to extract entities from

**Returns:** List of named entities with labels

**Example:**
```yaml
compute:
  - function: named_entities
    field: entities
    row_args:
      text: review_text
```

##### paragraph_split
Split text into paragraphs.

**Arguments:**
- `text` (str): Text to split
- `sep` (str, default: "\n\n"): Paragraph separator

**Returns:** List of paragraphs

**Example:**
```yaml
compute:
  - function: paragraph_split
    field: paragraphs
    row_args:
      text: document
    args:
      sep: "\n\n"
```

##### sentence_split
Split text into sentences using spaCy.

**Arguments:**
- `text` (str): Text to split

**Returns:** List of sentences

**Example:**
```yaml
compute:
  - function: sentence_split
    field: sentences
    row_args:
      text: review_text
```

##### comment_list
Extract comments from a list of paragraphs.

**Arguments:**
- `paragraphs` (list): List of text paragraphs

**Returns:** List of comment strings

**Example:**
```yaml
compute:
  - function: comment_list
    field: comments
    row_args:
      paragraphs: text_paragraphs
```

#### File Operations Functions

##### file_from_re
Find the first file matching a regular expression pattern.

**Arguments:**
- `pattern` (str): Regular expression pattern
- `directory` (str, default: "."): Directory to search in

**Returns:** String filename or None

**Example:**
```yaml
compute:
  - function: file_from_re
    field: matching_file
    args:
      pattern: "review_.*\\.pdf"
      directory: "./reviews"
```

##### files_from_re
Find all files matching a regular expression pattern.

**Arguments:**
- `pattern` (str): Regular expression pattern
- `directory` (str, default: "."): Directory to search in

**Returns:** List of filenames

**Example:**
```yaml
compute:
  - function: files_from_re
    field: all_reviews
    args:
      pattern: "review_.*\\.pdf"
      directory: "./reviews"
```

##### pdf_extract_comments
Extract comments and annotations from a PDF file.

**Arguments:**
- `filename` (str): Path to PDF file

**Returns:** List of comments

**Example:**
```yaml
compute:
  - function: pdf_extract_comments
    field: pdf_comments
    row_args:
      filename: pdf_path
```

##### get_url_file
Download a file from a URL.

**Arguments:**
- `url` (str): URL to download from
- `filename` (str, optional): Local filename to save as

**Returns:** Path to downloaded file

**Example:**
```yaml
compute:
  - function: get_url_file
    field: local_file
    row_args:
      url: file_url
```

#### Data Processing Functions

##### liquid
Render a liquid template (alias for render_liquid with referia context).

**Arguments:**
- `template` (str): Liquid template string
- Additional context from data

**Returns:** Rendered string

**Example:**
```yaml
compute:
  - function: liquid
    field: formatted_text
    view_args:
      template: "Review #{{ id }}: {{ title }}"
```

##### max
Return the maximum value from a list.

**Arguments:**
- `values` (list): List of numeric values

**Returns:** Maximum value

**Example:**
```yaml
compute:
  - function: max
    field: max_score
    column_args:
      values: scores
```

##### len
Return the length of a list or string.

**Arguments:**
- `values` (list or str): Object to measure

**Returns:** Integer length

**Example:**
```yaml
compute:
  - function: len
    field: num_reviews
    column_args:
      values: reviews
```

##### sum
Calculate the sum of values.

**Arguments:**
- `x` (Series or list): Values to sum

**Returns:** Numeric sum

**Example:**
```yaml
compute:
  - function: sum
    field: total_score
    column_args:
      x: individual_scores
```

##### map
Apply a function to each element in a list.

**Arguments:**
- `entries` (list): List to map over
- `function` (callable): Function to apply

**Returns:** List of results

**Example:**
```yaml
compute:
  - function: map
    field: processed_items
    row_args:
      entries: raw_items
    function_args:
      function: process_item
```

##### return_longest
Return the longest item from a list.

**Arguments:**
- `items` (list): List of items (strings or lists)

**Returns:** Longest item

**Example:**
```yaml
compute:
  - function: return_longest
    field: longest_review
    column_args:
      items: reviews
```

##### return_shortest
Return the shortest item from a list.

**Arguments:**
- `items` (list): List of items (strings or lists)

**Returns:** Shortest item

**Example:**
```yaml
compute:
  - function: return_shortest
    field: shortest_review
    column_args:
      items: reviews
```

##### list_lengths
Return a list of lengths for each item in a list.

**Arguments:**
- `items` (list): List of items to measure

**Returns:** List of integer lengths

**Example:**
```yaml
compute:
  - function: list_lengths
    field: review_lengths
    row_args:
      items: reviews_list
```

##### next_integer
Add one to the maximum value in a series (useful for generating IDs).

**Arguments:**
- `values` (Series): Numeric values

**Returns:** Maximum value + 1

**Example:**
```yaml
compute:
  - function: next_integer
    field: new_id
    column_args:
      values: existing_ids
```

##### identity
Return the input value unchanged (useful for testing).

**Arguments:**
- `value` (any): Value to return

**Returns:** Same value

**Example:**
```yaml
compute:
  - function: identity
    field: copy_field
    row_args:
      value: original_field
```

##### remove_nan
Remove NaN/None values from a dictionary.

**Arguments:**
- `data` (dict): Dictionary to clean

**Returns:** Dictionary without NaN values

**Example:**
```yaml
compute:
  - function: remove_nan
    field: clean_data
    row_args:
      data: raw_data_dict
```

#### DataFrame Manipulation Functions

##### addmonth
Add a month column based on a source date field.

**Arguments:**
- `data` (DataFrame): DataFrame to modify
- `source` (str): Name of source date column
- `target` (str, optional): Name of target month column

**Returns:** Modified DataFrame

**Example:**
```yaml
precompute:
  - function: addmonth
    args:
      source: submission_date
      target: month
```

##### addyear
Add a year column based on a source date field.

**Arguments:**
- `data` (DataFrame): DataFrame to modify
- `source` (str): Name of source date column
- `target` (str, optional): Name of target year column

**Returns:** Modified DataFrame

**Example:**
```yaml
precompute:
  - function: addyear
    args:
      source: submission_date
      target: year
```

##### augmentmonth
Augment DataFrame with month column (preprocessor).

**Arguments:**
- `data` (DataFrame): DataFrame to augment
- `column` (str): Date column name

**Returns:** Modified DataFrame

**Example:**
```yaml
precompute:
  - function: augmentmonth
    args:
      column: created_date
```

##### augmentyear
Augment DataFrame with year column (preprocessor).

**Arguments:**
- `data` (DataFrame): DataFrame to augment
- `column` (str): Date column name

**Returns:** Modified DataFrame

**Example:**
```yaml
precompute:
  - function: augmentyear
    args:
      column: created_date
```

##### ascending
Sort DataFrame in ascending order.

**Arguments:**
- `data` (DataFrame): DataFrame to sort
- `column` (str): Column to sort by

**Returns:** Sorted DataFrame

**Example:**
```yaml
precompute:
  - function: ascending
    args:
      column: submission_date
```

##### descending
Sort DataFrame in descending order.

**Arguments:**
- `data` (DataFrame): DataFrame to sort
- `column` (str): Column to sort by

**Returns:** Sorted DataFrame

**Example:**
```yaml
precompute:
  - function: descending
    args:
      column: priority_score
```

##### columncontains
Filter DataFrame where column contains a specific value.

**Arguments:**
- `data` (DataFrame): DataFrame to filter
- `column` (str): Column to check
- `value` (str): Value to search for

**Returns:** Boolean Series for filtering

**Example:**
```yaml
compute:
  - function: columncontains
    field: filter_mask
    args:
      column: review_text
      value: "methodology"
```

##### columnis
Filter DataFrame where column equals a specific value.

**Arguments:**
- `data` (DataFrame): DataFrame to filter
- `column` (str): Column to check
- `value` (any): Value to match

**Returns:** Boolean Series for filtering

**Example:**
```yaml
compute:
  - function: columnis
    field: filter_mask
    args:
      column: status
      value: "approved"
```

##### onbool
Filter on boolean column value.

**Arguments:**
- `data` (DataFrame): DataFrame to filter
- `column` (str): Boolean column name
- `invert` (bool, default: False): Invert the filter

**Returns:** Boolean Series for filtering

**Example:**
```yaml
compute:
  - function: onbool
    args:
      column: is_published
      invert: false
```

#### Type Conversion Functions

##### convert_datetime
Convert column to datetime type (preprocessor).

**Arguments:**
- `data` (DataFrame): DataFrame to modify
- `columns` (list): Column names to convert
- `format` (str, optional): Date format string

**Returns:** Modified DataFrame

**Example:**
```yaml
precompute:
  - function: convert_datetime
    args:
      columns: ["submission_date", "review_date"]
      format: "%Y-%m-%d"
```

##### convert_int
Convert column to integer type (preprocessor).

**Arguments:**
- `data` (DataFrame): DataFrame to modify
- `columns` (list): Column names to convert

**Returns:** Modified DataFrame

**Example:**
```yaml
precompute:
  - function: convert_int
    args:
      columns: ["score", "ranking"]
```

##### convert_string
Convert column to string type (preprocessor).

**Arguments:**
- `data` (DataFrame): DataFrame to modify
- `columns` (list): Column names to convert

**Returns:** Modified DataFrame

**Example:**
```yaml
precompute:
  - function: convert_string
    args:
      columns: ["id", "category"]
```

##### convert_year_iso
Convert year column to ISO format (preprocessor).

**Arguments:**
- `data` (DataFrame): DataFrame to modify
- `column` (str): Column name to convert

**Returns:** Modified DataFrame

**Example:**
```yaml
precompute:
  - function: convert_year_iso
    args:
      column: year
```

##### augmentcurrency
Augment DataFrame with currency formatting (preprocessor).

**Arguments:**
- `data` (DataFrame): DataFrame to augment
- `column` (str): Column to format

**Returns:** Modified DataFrame

**Example:**
```yaml
precompute:
  - function: augmentcurrency
    args:
      column: amount
```

#### Date/Time Functions

##### fromisoformat
Parse ISO format date string to datetime object.

**Arguments:**
- `date_string` (str): ISO format date string

**Returns:** datetime object

**Example:**
```yaml
compute:
  - function: fromisoformat
    field: parsed_date
    row_args:
      date_string: iso_date
```

##### strptime
Parse date string using format specification.

**Arguments:**
- `date_string` (str): Date string to parse
- `format` (str): Format specification

**Returns:** datetime object

**Example:**
```yaml
compute:
  - function: strptime
    field: parsed_date
    row_args:
      date_string: date_text
    args:
      format: "%d/%m/%Y"
```

#### Visualization Functions

##### histogram
Create a histogram visualization of numeric data.

**Arguments:**
- `values` (Series or list): Numeric values to plot
- `bins` (int, optional): Number of bins

**Returns:** Histogram plot object

**Example:**
```yaml
compute:
  - function: histogram
    field: score_distribution
    column_args:
      values: scores
    args:
      bins: 20
```

##### bar_plot
Create a bar plot visualization.

**Arguments:**
- `data` (dict or DataFrame): Data to plot
- `x` (str, optional): X-axis column
- `y` (str, optional): Y-axis column

**Returns:** Bar plot object

**Example:**
```yaml
postcompute:
  - function: bar_plot
    field: category_chart
    args:
      x: category
      y: count
```

#### System Functions

##### most_recent_screen_shot
Get the filename of the most recent screenshot.

**Arguments:** None

**Returns:** String filename

**Example:**
```yaml
compute:
  - function: most_recent_screen_shot
    field: screenshot_path
```

### Registering Custom Functions

To register your own compute functions:

```python
from lynguine.assess.compute import Compute

class MyCompute(Compute):
    def _compute_functions_list(self):
        # Get base functions
        base = super()._compute_functions_list()
        
        # Add custom functions
        custom = [
            {
                "name": "my_function",
                "function": self._my_function_impl,
                "default_args": {
                    "param1": "default_value",
                },
                "docstr": "My custom function description.",
                "context": False,  # Set True if function needs compute context
            }
        ]
        
        return base + custom
    
    def _my_function_impl(self, text, param1="default"):
        """Implementation of my custom function."""
        # Your logic here
        return processed_text
```

### Function Registry Best Practices

1. **Naming Conventions**: Use descriptive, lowercase names with underscores
2. **Default Arguments**: Provide sensible defaults for optional parameters
3. **Documentation**: Always include a `docstr` describing the function
4. **Type Hints**: Use type hints in function implementations
5. **Error Handling**: Handle edge cases and invalid inputs gracefully
6. **Testing**: Write unit tests for each custom function
7. **Performance**: Consider caching for expensive operations
8. **Composability**: Design functions to work well with others in chains

### Singleton Output Reduction and Cache Checkpoints

Stages that aggregate tall `input` columns via `column_args` into corpus-level artefacts can declare `select:` alongside an explicit `index:` on `output` (or `cache`) without packing the tall table into a single wide row first (CIP-0028):

```yaml
inherit:
  directory: .
  filename: 02_embed.md
  along: output

output:
  type: parquet
  directory: .
  filename: codebook.parquet
  index: Name
  select: corpus
  columns:
    - concern_centroids
    - benefit_centroids

compute:
  - function: fit_codebook
    field: [concern_centroids, benefit_centroids]
    column_args:
      embeddings: embedding
      kinds: kind
```

`CustomDataFrame.from_flow` represents the `select:` store in memory as a `pd.Series` over its declared `columns` and updates (or appends) only the `(index, select)` row on `save_flows()`, preserving any sibling rows in a multi-row file. Downstream stages either consume the one-row artefact alone via `inherit: { ..., along: output }` or keep the tall `input` grain and broadcast the singleton artefact into `constants` via `inherit: { ..., along: input }`.

For intermediate checkpoints during long batch runs, `CustomDataFrame.save_cache_flows()` persists only `cache` partitions and leaves `output`, `parameters`, `also_materialize`, and `pack` untouched on disk.

## See Also

- [CustomDataFrame](modules/lynguine.assess)
- [Interface configuration](modules/lynguine.config)
- [Liquid Templates](https://shopify.github.io/liquid/)


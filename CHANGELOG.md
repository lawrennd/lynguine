# Changelog

All notable user-facing changes to lynguine are recorded here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versioning follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Breaking

- **`parameters` with several rows and no `select:` are refused**
  ([CIP-0048](cip/cip0048.md)). If the flow had an `input`, their values were empty. If not,
  saving replaced all the rows with one. Add `select:` with the key of the row to use.
- **Setting a column that holds one value for the whole frame from a `Series` is an error if the
  rows differ.** This applies to parameters and to stores with `select:`. The whole `Series` was
  stored as one value.

### Added

- **Fetch one record's file from an address in the data**
  ([CIP-0047](cip/cip0047.md)). `remote.url_field` names the column, and an application
  passes the record: `materialise(item, interface, values=record, check=...)`. These
  addresses must be public web addresses, with time and size limits. `remote.hosts` lists
  the sites allowed, and `remote.limits` changes the limits. Flows cannot use `url_field`.

### Changed

- The temporary file of a download has a name of its own (`<name>.<random>.part`), so the
  same file can be downloaded twice at once.

### Fixed

- **A flow with only an `output` that has `select:` keeps the other rows of its file.** Saving
  removed them.
- **Singleton stores stay singletons** ([CIP-0048](cip/cip0048.md)). `add_column`,
  `drop_column`, `frame[column] = Series`, `to_flow` and the methods that return a new frame,
  such as `sort_values()` and arithmetic, now work on an `output` with `select:`.
- A flow with only `parameters` saves them under their own row key, not as `default`.

- **An `output` with `select:` is no longer lost on save.** Sorting in place, `filter` and
  `update_from_pandas` turned its one row into a row for each input, and saving then wrote
  those over the file. `augment_with_df` damaged it too. It now keeps its value and row
  key. If the new rows differ, there is a `ValueError` and the frame does not change.
- Filtering a frame to no rows no longer clears its parameters.

## [0.2.0] — 2027-01-01

This release adds fetching data before it is read (`remote:`), which pods needs, and
makes saving safer. It has several breaking changes, so read those and the upgrade
notes first.

0.1.2 no longer works when newly installed, because it accepts python-liquid 3, which it
does not support.

### Breaking

- **Python >= 3.12 and python-liquid 3** ([CIP-0022](cip/cip0022.md)).
  ``pip install lynguine`` refuses Python 3.11. Liquid filters use
  ``FilterContext``; templates parse with ``Environment.parse`` and render
  with a mapping. Consumers still on 3.11 stay on the last
  ``python-liquid>=2,<3`` lynguine.
- **Google Sheets support is now an extra** ([CIP-0029](cip/cip0029.md)). Install
  `lynguine[gsheets]` for `type: gsheet`. Without it, those flows raise an
  `ImportError` that names the extra. `pyzmq` and `wget` are no longer installed, so
  declare them yourself if you use them.
- **pandas 2.3 and 3.x are both supported** ([CIP-0023](cip/cip0023.md)). The
  dependency range is `pandas>=2.3.0,<4`, and the lockfile resolves pandas
  3.1.2. Undeclared string columns in the store stay `object`, and missing
  cells stay `None`, on both pandas versions. Callers that build a plain
  `DataFrame` under pandas 3 and then pass it into lynguine will see those
  columns normalised on entry.
- **Grain-changing `inherit` without `along:` and mismatched child `input` grains now raise `ValueError`** ([CIP-0028](cip/cip0028.md)). Inheriting a parent whose `output` changes grain (`explode`, `pack`, singleton `select`, or a different `index`) requires `inherit.along` or `ignore: [output]`; non-writable parents also detach `pack`, `cache`, `series_cache`, `parameter_cache`, `global_cache`, `writedata`, and `writeseries` (plus `compute` when `along` is set or `output` is ignored) so child saves never overwrite parent stores.
- **`set_credential` without `provider_name` persists to encrypted files** ([CIP-0026](cip/cip0026.md)). It raises if no master key is available instead of writing process-only `LYNGUINE_CRED_*` variables. Pass `provider_name='EnvironmentCredentialProvider'` for an explicit env write. Reads stay env-then-file.
- **`cam_panel_application.v1` is no longer a packaged strategy.** Applications keep their own form strategy file and pass its path as `strategy:`.
- **`current` and `former` need the date** ([CIP-0044](cip/cip0044.md)).
  These functions in `lynguine.util.dataframe` take `today` as a required keyword
  argument, and no longer read the clock.
- **Credential access rules now restrict access.** Once a policy has a rule, a request
  that no rule grants is refused. A policy with no rules still allows everything. A
  Google Sheets credential that is refused, or over the limit of 100 requests a minute,
  is now an error, and no longer falls back to credentials in the configuration.
- **A view's `local` values apply only to that view and the views inside it.** They used
  to be picked up by every later view in the same process. If you relied on this, set
  them in each view, or on the `list` that holds them.

### Security

- **Security:** a `data_resources` catalogue entry can no longer write files
  outside its cache directory through absolute or `../` paths.
- Private keys that start `-----BEGIN PRIVATE KEY-----`, the form that Google service
  accounts use, are now hidden in logs. Check any older logs that could hold one.
- The local server no longer sends tracebacks to clients, unless it is started with
  `--debug`.

### Added

- **A date for each run** ([CIP-0044](cip/cip0044.md)).
  `Compute`, `Compute.from_flow`, `CustomDataFrame.compute_from_flow` and
  `CustomDataFrame.from_flow` take `run_date`, and flows read it as the constant
  `run_date`. lynguine never fills it in. With one, `today` returns it.
- **List the compute functions a flow names** ([CIP-0044](cip/cip0044.md)).
  `lynguine.assess.policy.functions_used(interface)` returns each function and where it
  is named, without loading any data.
- **Named flow publish and subscribe** ([CIP-0027](cip/cip0027.md)).
  Outputs may declare ``publish.name``. Inputs may subscribe with
  ``remote.type: flow``. ``FlowRegistry`` stores inspectable YAML
  bindings. ``flow`` is a reserved builtin remote type.
- **Declared per-column dtypes** ([CIP-0024](cip/cip0024.md)).
  Interfaces may declare a top-level ``dtypes:`` mapping. Declared
  columns cast on load, ``get_value`` returns ``None`` for missing typed
  cells, and writers honour the declaration. Existing parquet
  ``dtypes: [{field, type}]`` lists still work. Undeclared columns keep
  the CIP-0023 default.
- **Term-based text and PDF redaction** ([CIP-001A](cip/cip001A.md)).
  Flows can collect or accept an explicit term list, then apply it with
  `redact_text` / `apply_redact_text` or `redact_pdf`. Whole-word names
  leave ordinary words intact. Empty expected terms or zero matches
  return a `warnings` payload.
- **Pluggable `remote.type` materialisers** ([CIP-0038](cip/cip0038.md)).
  Packages outside lynguine can register a file-producing remote with
  `register_remote_type`. Builtin `url` / `github` / `data_resources` stay
  reserved. Unknown names list builtin and plugin remotes.
- **Optional `remote:` materialise before local read** ([CIP-0009](cip/cip0009.md)).
  An interface item can fetch a URL, clone a Git repository, or expand a
  `data_resources` catalogue into a local cache, then read with the existing
  `type:`. A filename that looks like a URL is not fetched. Directory
  discovery keeps CIP-000F `source:` lists. Live readers (`gsheet`, CIP-0019
  plugins) stay readers. See the getting-started page for remote materialise.
- **`store_args` reads a column of a declared store** ([CIP-0031](cip/cip0031.md)).
  A compute entry can pass `quotes: {store: phrases, column: quote}` and receive
  a list from that sidecar. Optional `align` reindexes to another store;
  optional `default` covers a file that is not on disk yet. The focused frame
  is unchanged.
- **More options for `type: csv`:** `column_names` for files with no header row,
  `encoding` (reading and saving) and `missing_values`. Pandas spellings such as
  `sep`, and likely typos, now log a warning. They are still ignored.
- **Two-stage `data_resources` flows.** `remote.catalogue` accepts a mapping with
  `directory`, `filename` and its own `remote:` block, so one interface fetches a
  catalogue and then a named dataset. A plain path still works. This replaces the
  documented `cache:` form, which never loaded.
- **Row-number index.** `index: {type: row_number, name: row}` numbers the rows of
  an input that has no key column. All rows are kept, in file order.
- **`on_duplicate_index: raise`** stops with an error when index values repeat. The
  default, `keep_first`, still drops later rows and logs a warning, which now says
  how many rows were removed.
- **Key morphisms on `inherit`, singleton `output` reduction (`select:`), and `save_cache_flows()`** ([CIP-0028](cip/cip0028.md)). `inherit.along` declares explicit grain transitions (`output`, `{key: <fk>}` with default `validate: many_to_one` and optional `normalize: casefold`, `input`, or `pack`). Declaring `select:` alongside an explicit `index:` on `output` (or `cache`) exposes a singleton `pd.Series` reduction target over tall inputs and updates (or appends) only the selected row when saving into a multi-row file. `CustomDataFrame.save_cache_flows()` persists `cache` partitions without rewriting `output`, `parameters`, `also_materialize`, or `pack`. `output.explode` supports `drop_incomplete` and preserves output-only columns across `from_flow` → `save_flows()` re-saves.
- **Strategy files and `patterns` for `form_fields`** ([CIP-0013](cip/cip0013.md)). `strategy:` accepts a path to a strategy YAML file, which is loaded and registered under its `id`. The `form_fields` engine takes `patterns:` (field name → regex) for extra fields, set in the strategy file or as a compute arg.
- **OS keyring for the master key, persistent credential writes, and `lynguine-cred`** ([CIP-0026](cip/cip0026.md)). Optional extra `lynguine[keychain]` (`keyring` library). The master key resolves as constructor argument, then `LYNGUINE_MASTER_KEY`, then the OS credential store. Named secrets stay in `~/.lynguine/credentials/`. Console script `lynguine-cred` (also `python -m lynguine.security`) sets the master key and named credentials without a REPL.
- **Pluggable tabular IO types** ([CIP-0019](cip/cip0019.md)).
  `register_io_type` lets packages outside lynguine implement `type:` for
  live stores. Interface `plugins:` imports those modules before
  `from_flow` reads. Writes stay read-only unless the type registers a
  writer and the item sets `write: true`. A plugin declares
  `credential_type`; lynguine fetches the CIP-0005 secret named by
  `credential:` and passes `credential_value` into the reader. Builtin
  types are unchanged.
- **Inherited glob sources bind to `inherit.directory`** ([CIP-0018](cip/cip0018.md)).
  Specs that allocate by `glob`, or by `filename` together with `type`, rewrite
  a missing or relative `directory` against the parent. Absolute directories
  stay unchanged. `store_fields` is not a path spec (`filename` there is a
  column name).
- **Directory `exclude`** ([CIP-0018](cip/cip0018.md)). After glob, `regexp`,
  and `include_start_directory`, drop matches whose path relative to the
  source directory matches a listed pattern. `today/**` omits that directory
  and its descendants. Absent `exclude` keeps today's match set.
- **Labelled two-column form extraction** ([CIP-0013](cip/cip0013.md)).
  `form_fields` takes `layout: labeled_kv` (colon headers and consecutive
  label/value lines) and ships form type `labeled_kv_form.v1`. Strategy ids
  name the layout, not a funder. Flow kwargs overlay packaged YAML params.
- **Packed Recollective chatbot turns** ([CIP-0013](cip/cip0013.md)).
  `docx_chatbot.v1` splits a single paragraph that contains newline-separated
  bot/participant turns, and skips private-comment blocks.
- **Use fewer columns from a parent flow** ([CIP-0033](cip/cip0033.md)).
  `inherit.select_columns` and `inherit.ignore_columns` narrow every read in the chain,
  so that large columns such as embeddings are not loaded.
- **`type: parquet_directory`** ([CIP-0037](cip/cip0037.md)) reads a folder of Parquet
  files, and records which file each row came from. It is read-only.
- **Explode lists whose items have no key** ([CIP-0035](cip/cip0035.md)).
  `explode.field` can name several lists, with `source`, `position` and a composite
  `key`. `pack` can also explode ([CIP-0014](cip/cip0014.md)).
- **`payload_field` for directory sources** ([CIP-0036](cip/cip0036.md)) reads files
  whose top level is a list.
- **`output.also_materialize`** writes a second file of joined inputs and outputs on
  save. `input.explode` now runs after input computes.
- **`normalize: casefold` on joins** ([CIP-001C](cip/cip001C.md)) matches keys whatever
  their case.
- **`get_cell` and `set_cell`** ([CIP-0040](cip/cip0040.md)) read and write a cell by
  index without moving the focus. Views, tallies and mappings also accept an index.
- **Computes that return named outputs** ([CIP-001F](cip/cip001F.md)) are assigned by
  name. `skip_if_inputs_unchanged: true` skips a compute whose inputs are the same.
- **`Compute.plan`, `call` and `apply`** ([CIP-0034](cip/cip0034.md)) are the separate
  steps of `Compute.run`.
- **Candidate functions under the `development` profile** ([CIP-0025](cip/cip0025.md)).
  Functions not yet admitted to vongole can be loaded from `candidate_paths`.
- **Parquet output accepts declared column types.** A column that cannot be written is
  now named in the error.
- **Markdown files as YAML stores.** `type: yaml` reads and writes `.md` files, with the
  text below the front matter in `content`.
- **`pdf_outline_ranges`** finds page ranges from a PDF's bookmarks, and
  `audit_extract_anonymisation` flags names left in extracted text.

### Changed

- **vongole is now a core dependency** ([CIP-0021](cip/cip0021.md)). Version 0.1.0a12 or
  later is needed. `lynguine[assess]` still works, and adds nothing.
- **YAML and Parquet stores load much faster** ([CIP-001D](cip/cip001D.md)). In our
  benchmark, a 12 MB YAML store took 2.3 seconds, down from 45.
- **Computes that read the clock are deprecated** ([CIP-0044](cip/cip0044.md)).
  The function `today` without a run date, and Liquid's `date` filter for `"now"`,
  `"today"` or a date with a part missing (such as `5 March`), now log a warning. Their
  results are the same for now, but they will stop working in a later release. Use
  `run_date` instead.
- **`render_liquid` no longer needs the engine** ([CIP-0044](cip/cip0044.md)).
  Results are the same. An engine with its own Liquid filters still uses them.
  `lynguine.util.text.render_liquid(compute, template)` still works.
- **Computes no longer move the focus** ([CIP-0040](cip/cip0040.md)).
  `Compute.plan`, `run` and `run_pipeline` accept `index`, `selector` and
  `subindex`. `Compute.apply` writes to the plan's record and leaves the focus where
  it is. `run_all` no longer calls `set_index`, so hooks that a subclass runs there
  do not run, and a compute on a series column uses each record's own default entry
  rather than the subindex in focus.
- **`import lynguine` loads submodules on first use** ([CIP-0041](cip/cip0041.md)).
  Importing `lynguine.config.interface` no longer loads pandas. Public names
  are unchanged, but import errors in a submodule now appear when it is first
  used, and code that needs pandas must import it.
- **Local server mode is the closed CIP-0008 contract.**
  ``lynguine.server`` and ``ServerClient`` keep a localhost process loaded
  for repeated subprocess calls. Direct ``CustomDataFrame.from_flow``
  stays the default. Remote bind, auth, and TLS are parked as CIP-0039.

### Fixed

- **JSON stores can hold dates.** Saving a table with dates, missing dates or numpy
  arrays as JSON failed. Dates are now written as ISO 8601 text, and missing values as
  `null`, where `NaN` gave a file that was not valid JSON. Dates are read back as text,
  unless the column is declared as `date` or `datetime` under `dtypes:`. Infinite
  numbers are now refused. Errors name the column.
- **A false value from a boolean column is now false in Liquid.** `{% if flag %}` showed
  its content when `flag` was false, and `{% if flag == false %}` did not. `{{ flag }}`
  now gives `true` or `false`, where it gave `True` or `False`, so change any template
  that compares it with the text `"True"` or `"False"`.
- **An interrupted or failed write no longer destroys the existing file.** YAML, JSON
  (both also gzipped), CSV, Excel, Parquet, Markdown and BibTeX files are written to a
  hidden temporary file, which then replaces the old one. A symbolic link stays a link,
  and permissions are kept. A process that is killed can leave a `.lynguine-*.part` file,
  which is safe to delete.
- **Git no longer crashes after an `http://` download on macOS.** In one process,
  a `remote: {type: url}` item with an `http://` address could make the next
  `remote: {type: github}` item fail with `exit code(-11)`.
- **PDF whole-word redaction** ([CIP-001A](cip/cip001A.md)). `redact_pdf`
  boxes whole-word terms from word tokens, so `At` no longer blacks letters
  inside `Mathematics` and `Ali` no longer blacks `Ali` inside `Alice`.
  Literal terms such as emails still use substring search.
- Downloads no longer need `tqdm`, which was never declared as a dependency. The
  progress bar appears only if it is installed.
- An interrupted download no longer leaves a partial or empty file that later runs
  treat as cached.
- Catalogue paths resolve correctly when the interface directory is relative, and
  when the interface is inherited from another directory.
- `from_flow` raises when several rows load but the index column has no values,
  instead of silently reducing the table to one row. This happened when `index`
  named a column that was listed in `columns` but missing from the source.
- **`remote.type: data_resources` builds the same URLs as pods.** A base URL
  without a trailing slash no longer loses its last segment, and spaces in file
  and directory names are percent-encoded. Local file names are unchanged.
- **`prompt_stdin` no longer loops when standard input is closed.** It raises
  `EOFError`, with a message naming `overide_manual_authorize`.
- Inherited `constants` merged from parent and child now carry `index`
  (parent first, then child), as `input` does, so chains that repeat the same
  constants load instead of raising `Missing index field`. The parent-parameters
  inheritance path no longer misspells `constants` when updating its mapping.
- `markdown2html` (and Liquid `markdownify`) enable Python-Markdown's
  `tables` extension so GitHub-style pipe tables render as HTML.
- **Tallies no longer repeat one entry.** A tally with `which: all` could show the first
  entry each time, with no error. This was in 0.1.2, so check text made with it. `pop`,
  `bottom`, `previous` and `next` always failed, and now work.
- **Multiline YAML text with control characters can be read back.** It was written in a
  form that could not be loaded.
- **Google Sheets columns use their declared types.** They were always read as text. A
  cell that does not match is now an error that names the row and column.
- The `to_i` Liquid filter no longer rounds whole numbers of more than about 16 digits.
- `CustomDataFrame.from_dict`, `dot`, `@` and multiplying by a number no longer fail.
- Parameter columns that hold lists, and input computes that return a list of one item,
  are kept as lists.
- Parquet columns that mix text and dictionaries can be saved.
- Checking whether a frame is empty no longer builds the whole joined table, which could
  use up all memory.
- `markdown2html` keeps MathJax delimiters, so that maths is displayed.
- `convert_year_iso` accepts full dates such as `"2020-03-04"`.

### Documentation

- `CustomDataFrame.pivot_table` is documented as a lossy presentation
  snapshot ([CIP-0012](cip/cip0012.md), docs-only close): not for editable
  scores; prefer a tall store plus views.
- Getting-started page for document segmentation, compressed from
  [CIP-0013](cip/cip0013.md): readers, `strategy: auto` vs explicit id,
  aspects, explode grain, chrome filters, and scan detection. OCR stays
  follow-on.
- Getting-started pages for `remote:` materialise and path confinement,
  compressed from CIP-0009, CIP-000A, and CIP-000D.
- Credential docs record CIP-000B identifier fingerprints in logs and
  `audit.log`.
- Worked `document_segment` YAML under `examples/document_segment/`
  ([CIP-0013](cip/cip0013.md)): `strategy: auto` vs `pub_dialogue.v1`,
  explode grain, scan detection, and chrome-filter flags.
- Documented that a shared `constants` directory outside the review tree is allowed
  by the caller passing it in `allowed_roots`; YAML cannot enlarge the path jail.

### Known limitations

- `from_flow` still hardcodes `strict_columns=False`, so a missing input column is not an
  error.
- `Compute.filter`, and `compute` entries in views, do not work.
- The documented credential migration tools do not all work.
- On macOS, starting another program after an `http://` download can crash. Git is not
  affected.

### Upgrade

```bash
pip install -U lynguine
```

This needs Python 3.12 or later. Add extras as needed, for example
`lynguine[gsheets,parquet,keychain]`.

- If a flow inherits from one whose `output` changes grain, add `inherit.along` or
  `ignore: [output]`.
- `set_credential` without `provider_name` needs a master key.
- Change Liquid templates that compare a value with the text `"True"` or `"False"`.

## [0.1.2] — 2026-10-24

Snapshot of the document, access, and confinement work that has been on
`main` since 0.1.1 (PyPI, 6 July 2024). This is not a claim that every CIP
is closed. Several slices remain follow-on and are listed below.

Documentation: [Read the Docs](https://lynguine.readthedocs.io/en/latest/)
and [GitHub Pages](https://lawrennd.github.io/lynguine/).

### Breaking

- **Configured paths are confined to allowed roots** ([CIP-000A](cip/cip000A.md)).
  `Interface.from_file`, `SessionManager.create_session`, and access-stage
  filenames from interface YAML resolve under `allowed_roots`. The default
  root is the interface directory (the directory already used to join
  files). Absolute paths *outside* that directory — for example
  `/tmp/foo.yml` named from a project interface — now raise
  `lynguine.access.paths.PathEscapeError` unless you add that root or opt
  out.

  Opt-out is explicit: pass `allowed_roots=None` or `unbounded_paths=True`
  at the flow entry point. YAML `allowed_roots` cannot enlarge the jail.
  Primitive helpers such as `read_yaml_file("/Users/me/data.yml")` are
  unchanged; they remain trusted-caller APIs.

  `inherit.directory` is a trusted config mechanism: the inherit directory
  and the parent’s roots are unioned into the child. Relative inherited
  `filename` specs bind to `inherit.directory`. Paths that appear only
  inside YAML and sit outside those roots still raise `PathEscapeError`.
  HTTP / `from_cwd_file` inherit outside the process CWD still PathEscapes.

- **NumPy 2** is now required (`numpy >= 2.0.0`). 0.1.1 pinned
  `numpy >= 1.0.0,< 2.0.0`.

Python remains `>= 3.11,< 4.0`, as in 0.1.1.

### Added

- Optional **`documents` extra** (`pymupdf`, `python-docx`): pluggable PDF,
  DOCX, Markdown, and YAML form-field readers with layout strategies and
  `document_segment` ([CIP-0013](cip/cip0013.md)). Strategies on `main`
  include `pub_dialogue.v1`, DOCX dialogue strategies, academic references,
  `cam_panel_application.v1`, and `socratic_markdown.v1`.
  Install with `pip install 'lynguine[documents]'`.

- Optional **`parquet` extra** (`pyarrow >= 19,< 27`): named stores with
  `type: parquet` ([CIP-0015](cip/cip0015.md)).
  Install with `pip install 'lynguine[parquet]'`.

- **Gzip YAML/JSON stores** without changing logical `type: yaml` /
  `type: json`. Compression is declared by suffix (`.yml.gz`, `.json.gz`)
  and/or `compress: gzip`. `store_stat` reports path, exists, mtime, size,
  and codec without loading the table ([CIP-0015](cip/cip0015.md)).

- **Explode and pack** as Access IO: explode a list field to one row per
  item; pack selected columns into one corpus row of aligned array fields
  ([CIP-0014](cip/cip0014.md)). Packed YAML writes omit embeddings while
  pack still sees them.

- **`wide_flatten`**: many tall rows to one wide row whose column names
  incorporate the former index values. Outer `index` is the singleton
  result label (wrapping index). Writable scores stay on the tall store;
  wide names are a view unless the flow explicitly unflattens
  ([CIP-0010](cip/cip0010.md)).

- **Recursive directory discovery and field projection** for YAML (and
  sibling directory types): `**/` globs walk nested trees; each file can
  contribute an explicit field projection instead of a full
  `json_normalize`. `include_start_directory` supports descendants-only
  discovery ([CIP-000F](cip/cip000F.md)).

- **Encrypted credential storage** for API keys and similar secrets
  (AES-256 at rest, multiple backends, audit logging)
  ([CIP-0005](cip/cip0005.md)). Credential identifiers in logs are hashed
  rather than written in the clear ([CIP-000B](cip/cip000B.md)). See the
  [security guide](https://lynguine.readthedocs.io/en/latest/security/).

### Changed

- **Join overlap is earlier-wins.** `hstack` and `CustomDataFrame.to_pandas()`
  no longer raise pandas `columns overlap` / `MergeError` when later
  sources share a name (including a third source recreating `col_right`).
  Later colliding columns are dropped. Two-way overlap still suffixes the
  right copy when `rsuffix` is set
  ([CIP-000E](cip/cip000E.md); [stacking docs](https://lawrennd.github.io/lynguine/getting_started/stacking.html)).

- **Liquid mapping is demand-driven.** `liquid_to_value` fetches only the
  identifiers the template names. `mapping()` with no arguments still
  returns the full-row dict. Debug logs do not stringify cell values
  ([CIP-0016](cip/cip0016.md)).

- GitPython is pinned `>= 3.2.1` (Dependabot; was an open pip CVE on 3.1.x).
- `cryptography >= 50.0.0`.

### Fixed

- `wide_flatten` restores wrapping `index` after finalize so singleton
  frames load (`Missing index field` on referia root overview configs)
  ([PR #33](https://github.com/lawrennd/lynguine/pull/33)).
- Inherited data paths bind a missing or relative `directory` to
  `inherit.directory` so parent files are not resolved against the child
  ([PR #56](https://github.com/lawrennd/lynguine/pull/56)).
- `save_flows` no longer writes an unnamed index as CSV column 0
  ([PR #44](https://github.com/lawrennd/lynguine/pull/44)).
- `CustomDataFrame.at` no longer writes cache values into an empty output
  ([PR #42](https://github.com/lawrennd/lynguine/pull/42)).
- Nested YAML constants load as a single row
  ([PR #34](https://github.com/lawrennd/lynguine/pull/34)).

### Documentation

- Getting-started pages for stacking/joins, directory sources, and column
  management, compressed from closed CIPs.
- Read the Docs install uses current Poetry build jobs (the old
  `python.install.method: poetry` keys were removed upstream).
- GitHub Actions publishes to PyPI when a GitHub Release is published
  with tag `vX.Y.Z` matching `poetry version`.

### Known limitations

These ship with 0.1.2 rather than blocking it:

- CIP-0013 is still In Progress: example flow YAML is missing; OCR is an
  explicit follow-on.
- CIP-0014 is still In Progress: `file_catalog` helper and explode/pack
  edge cases (empty pack, inherit skip, explode-then-pack, parameter nulls).
- CIP-0015’s gzip/parquet checklist is complete; the CIP status field is
  still In Progress.
- `from_flow` still hardcodes `strict_columns=False`.
- CIP-000A CodeQL dismissals for remaining primitive `open()` alerts live
  on [CIP-000D](cip/cip000D.md) and are not closed.
- LLM extraction remains in referia ([CIP-0004](cip/cip0004.md) is
  Proposed).

### Upgrade

```bash
pip install -U 'lynguine[documents,parquet]'
```

Omit the extras if you do not need PDF/DOCX readers or parquet stores.
If a flow names files outside the interface directory, add that directory
to the caller’s `allowed_roots`, use `inherit.directory` for parent
configs, or pass `unbounded_paths=True` at the trusted local entry point.

## [0.1.1] — 2024-07-06

First release on PyPI.

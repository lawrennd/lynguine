# lynguine


![Tests](https://github.com/lawrennd/lynguine/actions/workflows/python-tests.yml/badge.svg)
[![Documentation](https://github.com/lawrennd/lynguine/actions/workflows/docs.yml/badge.svg)](https://lawrennd.github.io/lynguine/)
[![ReadTheDocs](https://readthedocs.org/projects/lynguine/badge/?version=latest)](https://lynguine.readthedocs.io/en/latest/)


[![codecov](https://codecov.io/gh/lawrennd/lynguine/branch/main/graph/badge.svg)](https://codecov.io/gh/lawrennd/lynguine)

The `lynguine` library is a data-oriented architecture (DOA) library for managing data flows. Other libraries such as `lamd` and `referia` build on it.

## Quick Links

- [Documentation](https://lynguine.readthedocs.io/)
- [Code Improvement Plans](cip/)
- [Project Backlog](backlog/)

## Installation

Python 3.12 or later:

```bash
pip install lynguine
```

The core install covers local YAML, Markdown, CSV, Excel, BibTeX and fake-data flows. Other sources need an optional extra, for example `pip install 'lynguine[gsheets,parquet]'`:

| Extra | Enables |
|---|---|
| `gsheets` | `type: gsheet` (Google Sheets read/write). Without it, gsheet flows raise `ImportError` naming the extra. |
| `server` | HTTP client (`lynguine.client.ServerClient`, `requests`) for server mode |
| `documents` | PDF and Word document readers (PyMuPDF, python-docx) |
| `parquet` | `type: parquet` stores (pyarrow) |
| `keychain` | OS keyring storage for the credential master key |
| `fake` | `mimesis` for `type: fake`; currently also a core dependency, declare it if you rely on fake data |

From a clone of this repository: `pip install .` or `uv sync --extra documents --extra parquet --extra gsheets --extra server --group dev`.

Assessment compute via vongole (CIP-0007) is part of the core install; `lynguine[assess]` remains as a no-op alias for older install commands. Select the engine with interface `compute_profile: restricted` / `unrestricted`, or inject `compute=` / `compute_cls=`. Omitting the profile keeps the lynguine access engine; there is no silent vongole import.

The library is organised as `config`, `access`, and `assess`.

### Config 

First `config` which consists of `interface` and `context`. 

`context` defines the `Context` object which is used to store information about the context, such as machine type etc. On the other hand`interface` defines the `Interface` object that's used for defining inputs and outputs which defines connections to other 'black box processes'. 

#### A short example

The local context can be loaded in using the following command.
```
import lynguine as ln

ctxt = ln.config.context.Context()
```

### Interface

The `interface` module contains the key structure of `lynguine`. It specifies incoming and outgoing flows, as well as computational operations. Each flow is specified in the following form.

```yaml
input:
  source:
```

There are different forms of flow that can be considered. The `input` flow will not be modified and has a different entry for each unique `index` value. The `constants` flow also cannot be modified, but has a single value that is returned regardless of index. 

Modifiable flows include `output` which has a uniquely indexed value for each column of the output. `parameters` which has a single value returned regardless of index and `series` which has a series of values (in the sense of `pd.Series`) for each unique index. The series has an additional `selector` that must be specified to return a unique entry from the series. 

#### `series`

What's the point in having a series? It can be useful if there's e.g. a time series or another set of values associated with the index.

#### Preprocessing

Preprocessing can be done with a compute field.

```yaml
input:
  compute:
    field: ColumnName0
    function: computeFunction
    args:
      arg1: argument1
      arg2: argument2
    row_args:
      arg3: ColumnName1
```

Often the data will be stored in another file (csv, excel, yaml etc) but sometimes it's convenient to store it as a `local` in a field calld 'data'. In the next example we do this to illustrate how the `compute` capability can be used to augment the file. Here two fields are added, the full name (used as an index) and the date of the run as an access date.

```python
import datetime
import yaml
from lynguine.config.interface import Interface
from lynguine.assess.data import CustomDataFrame

# Let's assume this is the text stored in the interface file
yaml_text = """input:
  type: local
  index: name
  add_columns:  # These columns are added if they aren't present.
  - prefix
  - suffix
  ignore_columns: # These columns are ignored even if they're present
  - email
  rename_columns:
    family: familyName
    given: givenName
  data:
  - family: Xing
    given: Pei
    email: pei@uni-got.ac.de
  - family: Venkatasubramanian
    given: Siva
    email: siva@microserve.com
  - family: Paz Luiz
    given: Miguel
    email: miguel@birkingham.ac.uk
  compute:  # compute is used for preprocessing as data is loaded
  - field: name # the field name is created from this compute command
    function: render_liquid
    args: # keyword arguments to pass to the function
      template: "{% capture index %}{% if prefix %}{{ prefix }} {%endif%}{%if familyName %}{{ familyName }} {%endif%}{% if suffix %}{{ suffix }} {%endif%}{%if givenName %}{{ givenName }}{%endif%}{% endcapture %}{{ index | replace: ' ', '_' | replace: '.', '' }}" # This is a liquid template to create an index from the name
    row_args: # arguments are taken from the same row
      givenName: givenName 
      familyName: familyName
  - field: accessDate
    function: render_liquid
    args:
      template: "{{ date }}"
      date: "{{ run_date }}" # the date of the run, given to from_flow below"""

interface = Interface.from_yaml(yaml_text)

data = CustomDataFrame.from_flow(interface, run_date=datetime.date.today())
print(data)
```

would create a new field `name` which is then used as the index.



### Access

Secondly the software uses the access, assess, address decomposition. `access` is used for accessing data and consists of `io` and `download`. `io` reads from and writes to formats such as `json`, `yaml`, `markdown`, `csv`, `xls`, and `bibtex`.

`download` fetches a URL or Git repository into a local cache after an explicit licence prompt. It does not turn a URL into a table on its own. Once a file is on disk, `io` loads it.

Interface items can declare an optional `remote:` block so `CustomDataFrame.from_flow` materialises that cache as an access-stage step before the usual `type:` read (CIP-0009). Directory discovery still uses CIP-000F `source:` lists; the two keys are orthogonal. Live stores such as `type: gsheet` or CIP-0019 plugins (`trello`, `imap`, …) remain readers — they do not use `remote:`.

```yaml
input:
  type: yaml
  filename: candidates.yml
  directory: .lynguine-cache/candidates
  index: Name
  remote:
    type: url
    url: https://example.org/lists/candidates.yml
    refresh: false
```

Pods-style catalogues (ods CIP-0003) are fetched in two stages: first the
catalogue file, then the files of one named dataset in it. Both are declared on
the item that reads the data:

```yaml
input:
  type: csv
  filename: steps-bmi-data.csv
  directory: .lynguine-cache/bmi_steps
  index:
    type: row_number
  remote:
    type: data_resources
    name: bmi_steps
    catalogue:                # stage 1: fetched if not already on disk
      directory: .lynguine-cache/pods-catalogue
      filename: data_resources.json
      remote:
        type: url
        url: https://raw.githubusercontent.com/lawrennd/ods/main/pods/data_resources.json
```

`catalogue` can also be a plain path to a file you already have. Do not declare
the catalogue under `cache:`, which is for tables of computed values. Each stage
has its own `refresh: true`. See `ods/examples/bmi_steps_lynguine_flow.yml`.

#### A short example

PMLR papers publish a `.bib` file (volume 1 is Gaussian processes in practice). After that file is local, `io` loads and writes BibTeX. The same path works for any `.bib` on disk. This example generates three entries, writes `sample.bib` in the current directory, and reads it back.

```python
import pandas as pd
from lynguine.access.io import read_bibtex, write_bibtex
from lynguine.util import fake

fake.random.seed(1)
details = {"filename": "sample.bib", "directory": "."}
entries = [fake.to_bibtex(fake.bibliography_entry()) for _ in range(3)]
write_bibtex(pd.DataFrame(entries), details)
df, details = read_bibtex(details)
print(df[["ID", "ENTRYTYPE", "year"]])
```

### Assess

Assess is about taking the raw data and processing it. Under `assess` `lynguine` provides `data` and `compute`. The `data` module provides a `CustomDataFrame` object that provides access to the data and manipulation capabilities. The `compute` module wraps compute functions for preprocessing and processing the data. The Config example above already loads a local table through `CustomDataFrame.from_flow`.

#### Working with Columns in CustomDataFrame

CustomDataFrame supports dynamic column creation and management:

```python
import pandas as pd
from lynguine.assess.data import CustomDataFrame

# Create a basic dataframe
df = CustomDataFrame(pd.DataFrame({'A': [1, 2, 3]}, index=['a', 'b', 'c']))

# Add columns using direct assignment (default: cache type)
df['B'] = [4, 5, 6]

# Add columns with explicit type using add_column()
df.add_column('output_col', [7, 8, 9], colspec='output')  # Saved to file
df.add_column('cache_col', [10, 11, 12])  # Temporary data

# Remove columns
df.drop_column('cache_col')

# Check column types
print(df.get_column_type('output_col'))  # 'output'
```

**Column Types (colspecs):**
- `input`: Read-only source data
- `output`: Mutable data written to files
- `cache`: Temporary intermediate calculations
- `parameters`: Global values without index
- `series`: Data with multiple rows per index

For detailed documentation, see the [Column Management Guide](https://lynguine.readthedocs.io/en/latest/getting_started/column_management.html).

### `compute`

The compute capability allows the user to specify computations that should take place on the data. The format is as follows.

```yaml
compute:
- field: accessDate
  function: render_liquid
  args:
    template: "{{ date }}"
    date: "{{ run_date }}"
```

`render_liquid` is one of the functions registered in lynguine. The Config example above uses it as `input.compute` while the table is loaded.

Compute functions in lynguine depend only on their input, so they do not read the clock. If a flow needs the date, give it one with `from_flow(interface, run_date=...)`, and use the constant `run_date`. See [the compute framework](docs/compute_framework.md#the-run-date). The older function `today` is deprecated.


### Util

The `util` module provides various utilities for working with data. They include 

* `dataframe` for operating on data frames. 
* `fake` for generating fake data.
* `files` for interacting with files.
* `html` for working with html.
* `liquid` for working with the liquid template language.
* `talk` for working with Neil's talk format.
* `tex` for working with latex.
* `text` for working with text.
* `yaml` for working with yaml.
* `misc` for other miscellaneous utilities.

### A short example

`fake` generates bibliography rows that `io` can write as BibTeX (the Access example above uses this).

```python
from lynguine.util import fake

fake.random.seed(1)
entry = fake.to_bibtex(fake.bibliography_entry())
print(entry["ID"], entry["ENTRYTYPE"], entry["year"])
```

### Tests

The tests are stored in the `tests` subdirectory. They use `pytest`.


#### A short example

With [uv](https://docs.astral.sh/uv/) installed you can run the tests using

```bash
uv run pytest
```

### Why lynguine?

The name is from linguine pasta: data-oriented architecture as streams of data. In Italian the word also means "little tongues", so there is a connotation of translation between services. This repository is **lynguine**.

## Credentials (optional)

Local YAML, CSV, and BibTeX flows do not need this. If you load Google Sheets or another authenticated source, a configuration value can be `${credential:KEY}` instead of a secret in YAML. Shipped backends are environment variables (`LYNGUINE_CRED_*`) and encrypted files under `~/.lynguine/credentials/`. Unlock the files with `LYNGUINE_MASTER_KEY` or the OS keyring (`lynguine-cred master set`, extra `lynguine[keychain]`). There is no cloud-vault backend.

Setup: [credentials user guide](docs/security/USER_GUIDE.md). Design: [CIP-0005](cip/cip0005.md).

## Interface YAML

A lynguine interface is a YAML file. It names inputs, outputs, and optional compute. Interfaces can inherit from other interfaces. The default filename is `_lynguine.yml`.

### Characteristics

1. **Hierarchical Structure**: Interfaces can inherit from other interfaces, allowing for reusable and extendable configurations.
2. **Data Specification**: Inputs, outputs, and other data-related specifications are clearly defined.
3. **Compute**: The file can specify `compute` operations on the data.
4. **Environment Variable Expansion**: Environment variables can be used within the configuration and will be expanded at runtime.

### Typical entries

A typical interface YAML contains the following entries:

#### `input`
Specifies the input data for the interface. This can include mappings and columns.

- **Type**: `dict`
- **Keys**:
  - `type`: The type of input (e.g., `hstack` for horizontal stacking).
  - `index`: The index of the input data.
  - `mapping`: A dictionary mapping input fields to their corresponding values.
  - `specifications`: A list of specifications for the input data.

##### Rows with no natural key

`index` names the column that identifies each row. If the source has no such column, ask for the rows to be numbered:

```yaml
input:
  type: csv
  filename: steps-bmi-data.csv
  index:
    type: row_number
    name: row   # optional; "row" is the default
```

Rows are numbered from 0 in file order, before any renaming, selection or compute. The name must not already be a column.

- To save results against these rows, use the plain name on the other store: `output: {index: row, ...}`. Declaring `type: row_number` there is an error.
- In an `hstack`, declare it on the first source and use its name as the `hstack` index. In a `vstack`, declare it on the `vstack` to number the combined rows.
- Row numbers identify rows only while the source keeps the same rows in the same order. If the file changes, saved results may line up with different rows. Prefer a real key for data you edit.

##### Repeated index values

By default `from_flow` keeps the first row for each index value, drops the rest and logs a warning. Set `on_duplicate_index: raise` to stop with an error instead:

```yaml
input:
  type: csv
  filename: patients.csv
  index: patient_id
  on_duplicate_index: raise   # or keep_first (default)
```

If several rows load but the index column has no values at all, `from_flow` always raises. This usually means the column named by `index` is not in the source.

#### `output`

Specifies the output data for the interface. This can include mappings and columns.

- **Type**: `dict`
- **Keys**:
  - `type`: The type of output (e.g., `hstack` for horizontal stacking).
  - `index`: The index of the output data.
  - `mapping`: A dictionary mapping output fields to their corresponding values.
  - `specifications`: A list of specifications for the output data.

#### `compute`

Defines the computations to be performed on the data.

- **Type**: `list`
- **Items**: Each item is a dictionary specifying a computation.
  - `field`: The field to be computed.
  - `function`: The registered compute function to run.

#### `cache`

Specifies the cache columns.

- **Type**: `dict`
- **Keys**:
  - `columns`: A list of columns to be cached.

#### `constants`

Defines constant values to be used in the interface.

- **Type**: `dict`
- **Keys**:
  - `type`: The type of constants (e.g., `hstack` for horizontal stacking).
  - `specifications`: A list of specifications for the constants.

#### `parameters`

Specifies parameters for the interface.

- **Type**: `dict`
- **Keys**:
  - `type`: The type of parameters (e.g., `hstack` for horizontal stacking).
  - `specifications`: A list of specifications for the parameters.

#### `inherit`

Specifies inheritance from another interface.

- **Type**: `dict`
- **Keys**:
  - `directory`: The directory of the parent interface.
  - `filename`: The filename of the parent interface.
  - `ignore`: A list of keys to ignore from the parent interface.
  - `append`: A list of keys
  
---

## Accessing data

The access phase obtains an electronic version of the data. `io` reads and writes the formats below. Specify them in the interface YAML.

### Data Formats

lynguine supports various data formats, each requiring specific information to be accessed. The following sections describe the required entries for each supported data format.

#### CSV

To access data from a CSV file, specify the following details:

```yaml
type: csv
filename: path/to/file.csv
header: 0  # Optional, default is 0
delimiter: ","  # Optional, default is ","
quotechar: '"'  # Optional, default is '"'
encoding: latin-1  # Optional, default is UTF-8
dtypes:  # Optional, specify data types for columns
  - field: column_name
    type: str_type
```

For a file with no header row, give the names in order. There must be one for each column. If `header` is also set, these names replace that header row:

```yaml
type: csv
filename: olympicMarathonTimes.csv
column_names: [year, pace]
```

`missing_values` lists values to read as missing, in addition to the usual ones such as an empty cell or `NA`. Use a mapping to apply them to particular columns:

```yaml
type: csv
filename: co2_mm_mlo.txt
delimiter: '\s+'  # any run of spaces or tabs
missing_values:
  average: [-99.99]
```

To keep only some columns, use `select_columns`, which works for every format. Include the `index` column in the list, unless it is a generated row number:

```yaml
type: csv
filename: patients.csv
index: patient_id
select_columns: [patient_id, age]
```

`encoding` also applies when saving. `column_names` is for reading only, because lynguine always saves a header row. Pandas names such as `sep` and `na_values`, and likely misspellings of these options, are logged as a warning and ignored.

#### Excel

To access data from an Excel spreadsheet, specify the following details:

```yaml
type: excel
filename: path/to/file.xlsx
sheet: Sheet1  # Optional, default is "Sheet1"
header: 0  # Optional, default is 0
dtypes:  # Optional, specify data types for columns
  - field: column_name
    type: str_type
```

#### JSON

To access data from a JSON file, specify the following details:

```yaml
type: json
filename: path/to/file.json
```

#### YAML

To access data from a YAML file, specify the following details:

```yaml
type: yaml
filename: path/to/file.yaml
```

A top-level **mapping** loads as a **single-row** table (useful for `constants` / parameters). All-scalar maps keep an explicit index (default `value`). Maps that mix scalars with nested dicts or lists (for example a Jekyll `_config.yml`) become one row with nested values as cell objects. A **sequence of mappings** remains a multi-row table.

Optional `fields` projects the document before the row is formed — top-level keys, dotted paths, or renamed projections via `path` / `liquid`:

```yaml
type: yaml
filename: _config.yml
fields:
  - github_username
  - field: github_repository
    path: ghub.repository
  - field: edit_base
    liquid: "https://github.com/{{github_username}}/{{ghub.repository}}"
```

#### Markdown

To access data from a Markdown file, specify the following details:

```yaml
type: markdown
filename: path/to/file.md
```

#### BibTeX

To access data from a BibTeX file, specify the following details:

```yaml
type: bibtex
filename: path/to/file.bib
```

#### Google Sheets

Google Sheets support needs the `gsheets` extra (`pip install 'lynguine[gsheets]'`). To access data from a Google Sheet, specify the following details:

```yaml
type: gsheet
filename: Google_Sheet_Name
sheet: Sheet1  # Optional, default is "Sheet1"
header: 0  # Optional, default is 0
dtypes:  # Optional, specify data types for columns
  - field: column_name
    type: str_type
```

#### Directory of Files

Directory readers allocate **one row per matched file**. Choose a typed reader for the file format (each has a default glob). The hosted guide is [Directory of files](https://lynguine.readthedocs.io/en/latest/getting_started/directory_sources.html).

| Type | Default glob | Reader |
|------|--------------|--------|
| `yaml_directory` | `*.yml` | YAML mappings |
| `json_directory` | `*.json` | JSON mappings |
| `markdown_directory` | `*.md` | Markdown (+ front matter) |
| `bibtex_directory` | `*.bib` | BibTeX |
| `docx_directory` | `*.docx` | Word documents |
| `directory` | `*` | Plain / auto by extension |
| `meta_directory` | `*` | Sidecar YAML meta files |

Shared options on each `source` entry (or, for `recursive` / `fields`, on the top-level details when omitted per source):

```yaml
type: yaml_directory
source:
  - directory: path/to/directory
    glob: "*.yml"           # Optional; defaults per type (see table)
    regexp: "^cfg_.*\\.yml$"  # Optional; filter on basename after expand
    recursive: false          # Optional; default false (flat discovery)
    include_start_directory: true  # Optional; false = descendants only
    exclude: []               # Optional; drop matches relative to directory
    fields:                   # Optional; project mapping keys before normalize
      - title
      - description
store_fields:                 # Optional; path metadata columns (defaults shown)
  directory: sourceDirectory
  filename: sourceFilename
  root: sourceRoot
```

**Defaults preserve existing behaviour:** omit `recursive` (or set `false`) for flat globs only; omit `fields` for full-document `json_normalize`; omit `include_start_directory` (or set `true`) to keep matches in the source directory itself; omit `exclude` to keep the full match set. The pattern `**` is meaningful only when `recursive: true`. Field projection applies to **mapping-valued** readers (YAML/JSON/etc.); non-mapping payloads warn and yield nulls for the listed fields. Set `include_start_directory: false` to omit files whose immediate parent is the source `directory` (nested matches remain). After that filter, `exclude: [today/**, year/**]` drops those relative paths (`today/**` matches the directory itself and every descendant). Inherited relative `filename` **or** `glob` specs bind to `inherit.directory`, so a child under `today/` still discovers from the parent catalog root.

Nested catalog example (opt-in recursive discovery + lean rows):

```yaml
type: yaml_directory
source:
  - directory: catalogs
    glob: "**/config.yml"
    recursive: true
fields:
  - title
  - description
  - date
store_fields:
  directory: sourceDirectory
  filename: sourceFilename
  root: sourceRoot
```

**Release note (CIP-000F):** `recursive` and `fields` are opt-in. Existing directory configs without these keys behave as before (non-recursive, full-document rows). Relative source directories no longer double-join glob matches.

To present directory rows as **one wide data point** (index-augmented column names) instead of a multi-row table, wrap the directory source in [`wide_flatten`](#wide-flatten-wide_flatten) (CIP-0010).

#### Local Data

To access data directly from the details file, specify the following details:

```yaml
type: local
data:
  - column1: value1
    column2: value2
  - column1: value3
    column2: value4
```

#### Fake Data

To access artificially generated data, specify the following details:

```yaml
type: fake
nrows: 100  # Number of rows to generate
cols:  # Specify columns and their types
  column1: random_string
  column2: random_integer
```

### Example Configuration

Here is an example configuration for accessing multiple data formats:

```yaml
input:
  type: hstack
  specifications:
    - type: csv
      filename: data/file1.csv
      header: 0
      delimiter: ","
    - type: excel
      filename: data/file2.xlsx
      sheet: Sheet1
    - type: json
      filename: data/file3.json
    - type: yaml
      filename: data/file4.yaml
    - type: markdown
      filename: data/file5.md
    - type: bibtex
      filename: data/file6.bib
    - type: gsheet
      filename: Google_Sheet_Name
      sheet: Sheet1
    - type: yaml_directory
      source:
        - directory: data/directory
          glob: "*.yml"
      store_fields:
        directory: sourceDirectory
        filename: sourceFilename
        root: sourceRoot
    - type: local
      data:
        - column1: value1
          column2: value2
        - column1: value3
          column2: value4
    - type: fake
      nrows: 100
      cols:
        column1: random_string
        column2: random_integer
```

This configuration specifies how to access data from various sources, including CSV, Excel, JSON, YAML, Markdown, BibTeX, Google Sheets, directories, local data, and fake data. Each data format has its own set of required and optional entries to ensure the data is accessed correctly.


## Stacking data

lynguine can stack `input` data horizontally (`hstack`) or vertically (`vstack`). These operations combine multiple data sources into a single entity. Overlapping columns follow an earlier-wins rule; see [Stacking and joining sources](https://lynguine.readthedocs.io/en/latest/getting_started/stacking.html).

### Horizontal Stacking (`hstack`)

Horizontal stacking (`hstack`) combines data sources by aligning them side-by-side based on a common key or index. This is useful when you have different sets of columns for the same set of rows.

#### Required Entries

- **type**: Must be set to `hstack`.
- **specifications**: A list of data sources to be horizontally stacked.
  - **on**: The column or index to join on. Default is `index`.
  - **how**: The type of join to perform (`left`, `right`, `outer`, `inner`). Default is `left`.
- **lsuffix**: Suffix to use for overlapping columns from the left data source. Default is an empty string.
- **rsuffix**: Suffix to use for overlapping columns from the right data source. Default is `_right`.
- **normalize**: Omit for case-sensitive join keys (default). Set `casefold` on a right specification to match keys with Unicode case folding while keeping the left side's spelling (CIP-001C). Prefer this for identifier-like keys only; collisions after casefold raise.

When two sources share a column, the first keeps the unsuffixed name and the second becomes `{column}{rsuffix}` (for example `crsid_right`). A later source that would recreate that suffixed name is dropped: earlier columns win. The same earlier-wins rule applies when `CustomDataFrame.to_pandas()` joins flows that share identity columns.

#### Example

```yaml
type: hstack
specifications:
  - type: csv
    filename: data/file1.csv
    on: id
    how: left
  - type: excel
    filename: data/file2.xlsx
    sheet: Sheet1
    on: id
    how: left
    lsuffix: _left
    rsuffix: _right
```

In this example, data from `file1.csv` and `file2.xlsx` are horizontally stacked based on the `id` column.

### Vertical Stacking (`vstack`)

Vertical stacking (`vstack`) combines data sources by aligning them one below the other. This is useful when you have the same set of columns for different sets of rows.

#### Required Entries

- **type**: Must be set to `vstack`.
- **specifications**: A list of data sources to be vertically stacked.
- **reset_index**: Whether to reset the index after stacking. Default is `False`.

#### Example

```yaml
type: vstack
specifications:
  - type: csv
    filename: data/file1.csv
  - type: excel
    filename: data/file2.xlsx
    sheet: Sheet1
reset_index: True
```

In this example, data from `file1.csv` and `file2.xlsx` are vertically stacked, and the index is reset after stacking.

### Combining Stacks

You can combine `hstack` and `vstack` operations to create complex data structures. For example, you can first horizontally stack multiple data sources and then vertically stack the result with another data source.

#### Example

```yaml
type: vstack
specifications:
  - type: hstack
    specifications:
      - type: csv
        filename: data/file1.csv
        on: id
        how: left
      - type: excel
        filename: data/file2.xlsx
        sheet: Sheet1
        on: id
        how: left
  - type: csv
    filename: data/file3.csv
reset_index: True
```

In this example, data from `file1.csv` and `file2.xlsx` are first horizontally stacked based on the `id` column. The result is then vertically stacked with data from `file3.csv`, and the index is reset after stacking.

### Wide Flatten (`wide_flatten`) and wide views

Guided by the [Authoritative Store and Views](tenets/lynguine/authoritative-store-and-views.md) tenet:

| Pattern | What | When |
|---------|------|------|
| **A (preferred for editable data)** | Tall store + virtual wide names via `wide_view_get` / `wide_view_set` | Catalog scores such as `complete`; Save writes tall columns |
| **B (materialized snapshot)** | Access `type: wide_flatten` → one wide row | Liquid/templates or one-shot flows; use `wide_unflatten` only if you must rebuild tall from wide |

This is **not** `series` (list-valued columns under a parent index) and **not** `hstack`/`vstack` (source concat). Aggregating `CustomDataFrame.pivot_table` is a different, often lossy, story: keep the thin pandas wrapper, do not treat the pivoted frame as editable scores, and prefer a tall store plus views (CIP-0010 Pattern A). CIP-0012 closed docs-only; there is no YAML `type: pivot` and no write-path unpivot.

#### Pattern B — access `type: wide_flatten`

- **type**: Must be `wide_flatten`.
- **specifications**: Nested data source (any `read_data` type). Declare tall identity with nested **`index`** (column promoted before flatten), or rely on the nested frame’s existing index.
- **separator**: Joiner between index and field (default `_`). Must not appear in index labels (v1).
- **order**: `index_then_field` (default) or `field_then_index`.
- **columns**: Optional value fields to widen; others dropped.
- **index** (outer / wrapping): Label of the **singleton wide row** (same role as wrapping `index` on `stack` / `local`). Omit for legacy label `0` (deprecated for new configs). Do **not** use outer `index` as the tall column name — put that on `specifications.index`.
- **keys_field**: Name of the ordered key-list column (default `flattenKeys`); set `false` to omit.

Nested `compute` on `specifications` runs on the multi-row frame; outer `compute` on the wide row uses thin `finalize_data` (see CIP-0011 for full phases).

```yaml
input:
  type: wide_flatten
  separator: "_"
  order: index_then_field
  index: root                 # singleton result label (REQ-000C)
  columns:
    - title
    - complete
  specifications:
    type: local
    index: id                 # tall identity before flatten
    data:
      - id: grant/a
        title: A
        complete: true
      - id: grant/b
        title: B
        complete: false
```

Result is one row indexed `root` with `flattenKeys: [grant/a, grant/b]` plus columns such as `grant/a_title`, `grant/b_complete`. Loop keys in Liquid with `flattenKeys`; do not parse column names in the application.

**Migration (CIP-0010 Phase 3):** configs that used outer `index: id` to mean “tall column” should move that key under `specifications` and set outer `index` to the overview/singleton label (or omit it for legacy `0`).

#### Pattern A — virtual wide view (Python)

Keep the tall frame as the store. Resolve wide names without changing shape:

```python
from lynguine.access.io import wide_view_get, wide_view_set

keys = list(df.index)
wide_view_set(df, "grant/a_complete", True, keys=keys, fields=["complete"])
value = wide_view_get(df, "grant/a_complete", keys=keys, fields=["complete"])
# df.shape unchanged; write_data sees tall columns
```

Helpers: `compose_wide_column_name`, `parse_wide_column_name`, `wide_unflatten_dataframe` (Pattern B inverse / tests).

**Release note (CIP-0010):** Additive and opt-in. Prefer Pattern A for writable scores; `type: wide_flatten` is a snapshot unless you explicitly unflatten.

---

## Compute operations

The `compute` field in an interface YAML file defines computations on the data. These can transform existing data, create new fields, or run across multiple fields.

### Compute Field Structure

The `compute` field is typically a list of computation specifications. Each computation is defined by a dictionary with the following key components:

```yaml
compute:
  - function: function_name
    field: output_field_name
    args:
      arg1: value1
      arg2: value2
    refresh: boolean
```

#### Key Components:

- **function**: The name of the function to be executed.
- **field**: The name of the field where the result will be stored. This can be a single field or a list of fields for functions that return multiple values.
- **args**: A dictionary of arguments to be passed to the function.
- **refresh**: (Optional) A boolean indicating whether to recompute the value even if it already exists. Default is `False`.

### Types of Compute Arguments

The `args` field can contain different types of arguments:

1. **Direct Arguments**: Simple values passed directly to the function.
2. **Column Arguments**: References to entire columns of data.
3. **Row Arguments**: References to values from the current row.
4. **View Arguments**: References to values processed through a view (e.g., formatted strings).
5. **Subseries Arguments**: References to subsets of data series.
6. **Function Arguments**: References to other compute functions.

### Example Compute Specifications

Lynguine’s live registry is small (access compute: `render_liquid`,
`document_segment`, `extract_references`, `extract_form_fields`). Arithmetic such
as `add` / `multiply` is **not** registered here — it lives in application
assessment compute today (**referia**; target **vongole**, CIP-0007).

```yaml
compute:
  # Live lynguine access compute
  - function: render_liquid
    field: review_date
    args:
      template: "{{ date }}"
    row_args:
      date: run_date  # given to from_flow by the application

  - function: render_liquid
    field: greeting
    view_args:
      template: "Hello {{ givenName }}"

  # Assessment arithmetic: referia today / vongole target (not lynguine)
  - function: add
    field: total
    row_args:
      a: score_a
      b: score_b
```

### Execution Order

Compute operations are executed in the order they are defined in the configuration file. This allows for dependencies between computations, where one computation may rely on the results of a previous one.

### Function List

The available functions for compute operations are defined in the `_compute_functions_list` method of the `Compute` class. This list includes the function name, the actual function object, default arguments, and an optional docstring.

### Error Handling

If a specified function is not found in the function list, a `ValueError` will be raised with an appropriate error message.

---

## Application keys (`review`)

An interface YAML may include a `review` list. lynguine stores those entries and can treat named `field`s as writable output columns. It does not implement the review widgets.

Widget layout, types, and interaction belong in the application (typically **referia**). Document `review` there, not as a lynguine interface feature.

---

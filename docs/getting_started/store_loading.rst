Faster store loading
====================

CIP-001D speeds declared store reads without changing configuration
meaning.

YAML: CSafeLoader when available
--------------------------------

Store YAML loads use libyaml-backed ``CSafeLoader`` when the install
provides it, and fall back to pure-Python ``SafeLoader`` otherwise.
Safe YAML 1.1 behaviour is unchanged; only speed and some error-message
wording differ.

Parquet: honour ``select_columns`` at read time
-----------------------------------------------

When a parquet store declares ``select_columns``, lynguine passes that
list into ``pyarrow`` **before** nested-cell conversion. The index
column is always included. Post-load selection remains as a check and
still errors clearly if a requested column is missing.

Nested list/array cells convert in bulk (Python ``list`` / scalars /
``None`` preserved). Stages that need only a few columns no longer pay
to materialise unused wide embeddings.

Neither change requires a new config key — declare the columns you
already meant to use.

Gzip YAML and JSON (CIP-0015)
-----------------------------

Logical ``type`` stays ``yaml`` or ``json``. Compression is declared by
the filename suffix (``.yml.gz``, ``.yaml.gz``, ``.json.gz``) and
optionally by ``compress: gzip``. ``compress: gzip`` with a filename
that does not end in ``.gz`` raises. A ``.yml`` file is never gunzipped
from magic bytes. Optional ``compress_level`` sets the gzip level
(default 6).

.. code-block:: yaml

   output:
     type: yaml
     filename: phrases.yml.gz
     index: phrase_id

``lynguine.access.io.store_stat`` returns path, exists, mtime, size, and
codec without loading the table.

Parquet tables (CIP-0015)
-------------------------

Install the extra: ``pip install 'lynguine[parquet]'``. A named parquet
store uses the same role keys as YAML:

.. code-block:: yaml

   output:
     type: parquet
     filename: phrases.parquet
     index: phrase_id

``select_columns`` still applies (CIP-001D). Directory globs of parquet
files use ``type: parquet_directory``; see :doc:`directory_sources`.

Store string columns and missing values (CIP-0023)
--------------------------------------------------

pandas 2.3 and 3.x are both supported (``pandas>=2.3.0,<4``). Undeclared
string columns in the lynguine store stay ``object``, and missing cells
stay ``None``, on both pandas versions. pandas 3 ``str`` /
``StringDtype`` columns are normalised on read and when a frame enters
``CustomDataFrame``.

Callers that build a plain ``DataFrame`` under pandas 3 and then pass it
into lynguine see those columns normalised on entry.

Declared column dtypes (CIP-0024)
---------------------------------

An interface may declare the logical type of a column with a top-level
``dtypes:`` mapping. Types are a property of the column, not of the
partition it currently lives in:

.. code-block:: yaml

   input:
     type: yaml
     filename: marks.yml
     index: crsid

   dtypes:
     crsid: str
     score: float
     submitted: datetime

The closed vocabulary is ``any``, ``str``, ``int``, ``float``, ``bool``,
``date``, ``datetime``, and ``structured``. Compute entries may also
declare ``dtype:`` for the field they produce. Unknown names fail at load.

Readers cast declared columns after the store is read. A value that
cannot be cast fails with source, row, column, expected type, and value.
``get_value`` and compute arguments return ``None`` for a missing typed
cell. ``set_value`` allows lossless writes such as ``3`` into a ``float``
column and rejects anything else. Undeclared columns keep the CIP-0023
default.

Parquet output still accepts the existing list form
``dtypes: [{field: volume, type: str_type}]``. The Interface mapping is
the store-shape declaration; writers use it to build a stable Arrow
schema. Excel writes numeric and date cells; YAML writes typed scalars
and ``null``.

JSON has no type for dates, so they are written as ISO 8601 text, such as
``2027-01-01T09:30:00``, and missing values as ``null``. They are read back
as text, unless the column is declared as ``date`` or ``datetime``.

``lynguine.util.dtypes.propose_dtypes`` inspects a loaded store and
drafts a ``dtypes:`` block for review. Nothing is inferred and frozen
automatically.

Two ``hstack`` sources that declare different types for the same column
fail at flow time.


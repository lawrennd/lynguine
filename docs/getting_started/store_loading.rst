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
``CustomDataFrame``. Declared per-column dtypes remain CIP-0024.

Callers that build a plain ``DataFrame`` under pandas 3 and then pass it
into lynguine see those columns normalised on entry.


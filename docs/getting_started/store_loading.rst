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

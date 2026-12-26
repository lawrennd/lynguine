Explode lists to rows and pack columns to a corpus row
======================================================

Grain changes are declared Access IO. Compute stays row-local. Two
reshape stores cover the usual document pipeline (CIP-0014): explode a
list field into one row per item, then pack selected tall columns into
one corpus row of aligned arrays.

These reshapes are distinct from :doc:`wide_flatten`. Wide flatten turns
N rows × M columns into one row of named columns. Pack turns N rows × K
columns into one row of K list cells, in index order.

Explode a list field
--------------------

Declare ``explode`` on the store that should hold the child grain.
``field`` names the list-of-mappings column. ``inherit`` copies parent
columns onto every child row. The output ``index`` must be unique.

.. code-block:: yaml

   input:
     type: yaml
     filename: documents.yml
     index: Name

   compute:
     - function: document_segment
       field: units
       row_args:
         path: filename
       args:
         strategy: auto
         aspect: body_chunks

   output:
     type: yaml
     filename: chunks.yml
     index: unit_id
     explode:
       field: units
       inherit:
         - Name
         - filename

After row-local compute, each parent row holds ``units: [{unit_id, text,
…}, …]``. Explode writes one output row per unit dict. Keys on the unit
become columns. Document strategies, readers, and scan detection are
:doc:`document_segment`.

If a prior Save already materialised the tall table and the list field
is gone, lynguine soft-skips explode on read (CIP-0020).

Keyless lists, position, and a composite key
--------------------------------------------

CIP-0014 assumed each item already carried a unique key. CIP-0035 adds
optional keys for lists such as citeproc ``author`` / ``editor``
mappings:

* ``position`` records each item's 1-based place in its list.
* ``field`` as a list, with ``source``, explodes several list fields
  into one child grain. ``source`` names the column that records which
  field each child came from.
* ``key`` builds the child index from named columns, joined by
  ``key_separator`` (default ``:``).

.. code-block:: yaml

   output:
     type: parquet
     filename: authorships.parquet
     index: appearance
     explode:
       field: [author, editor]
       source: role
       position: position
       key: [id, role, position]
       inherit: [id, volume]

The same keys work on an input ``explode``, so a stage can read a
paper-grain store and see appearance rows.

When none of the listed fields is a column, CIP-0020 treats the store as
already tall and warns. When some but not all listed fields are columns,
lynguine raises.

``drop_incomplete: true`` drops child rows that lack the incomplete
field rather than writing a partial key.

Pack columns to one corpus row
------------------------------

Pack is the inverse grain change. Declare a named ``pack`` store, not a
compute function:

.. code-block:: yaml

   pack:
     type: yaml
     filename: records.yml
     index: Name
     pack:
       columns:
         phrases: phrase
         embeddings: embedding
         doc_ids: doc_id
       index_value: corpus

Each ``pack.columns`` entry stacks that source column into one array
cell. Alignment is by tall-table row order. ``index_value`` defaults to
``corpus``. Missing embeddings abort the pack unless
``drop_incomplete: true`` is set.

A ``pack`` store may declare its own ``explode`` (mutually exclusive
with ``source``). That explodes the parent-grain join so the output
store can stay at parent grain, with the pack as a view.

See also
--------

* :doc:`document_segment` — PDF / DOCX / markdown into unit dicts
* :doc:`directory_sources` — list-valued files via ``payload_field``
* :doc:`stacking` — ``inherit.along`` after a grain change
* :doc:`store_loading` — gzip YAML and parquet encodings for packed
  arrays

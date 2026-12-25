Stacking and joining sources
============================

Lynguine combines sources with ``hstack`` (side by side) and ``vstack``
(one below the other). When several sources or flows share column names,
the join rule is explicit: **earlier wins**. Later colliding columns are
dropped rather than raising a pandas overlap error.

Horizontal stacking (``hstack``)
--------------------------------

``hstack`` aligns sources on a common key or index so each source
contributes columns for the same rows.

Required keys:

* ``type``: ``hstack``
* ``specifications``: list of nested source blocks

Optional keys (defaults shown):

* ``on``: join key (default ``index``)
* ``how``: ``left``, ``right``, ``outer``, or ``inner`` (default ``left``)
* ``lsuffix``: suffix for overlapping left columns (default empty)
* ``rsuffix``: suffix for overlapping right columns (default ``_right``)
* ``normalize``: omit for case-sensitive keys (default). Set
  ``casefold`` on a **right** specification to match join keys with
  Unicode case folding while keeping the left side's spelling
  (CIP-001C). Use only for identifier-like keys (for example CRSId or
  filesystem path stems). If two distinct keys on one side casefold to
  the same string, the join raises rather than dropping a row silently.

Two-way overlap keeps the left name and suffixes the right. A later
source that would recreate an existing suffixed name is dropped.

.. code-block:: yaml

   type: hstack
   specifications:
     - type: csv
       filename: data/people.csv
     - type: excel
       filename: data/scores.xlsx
       sheet: Sheet1
       on: id
       how: left

Identifier joins that must ignore case (roster lowercase, filenames
mixed case):

.. code-block:: yaml

   type: hstack
   specifications:
     - type: csv
       filename: data/students.csv
     - type: markdown_directory
       source:
         - directory: dialogues/
           glob: "*.md"
       index: crsid
       how: left
       normalize: casefold

Vertical stacking (``vstack``)
------------------------------

``vstack`` concatenates sources that share a column set.

* ``type``: ``vstack``
* ``specifications``: list of nested source blocks
* ``reset_index``: reset after concat (default ``false``)

You can nest ``hstack`` inside ``vstack`` (and the reverse).

Earlier-wins on overlapping columns
-----------------------------------

The same policy applies at two sites:

==================== ==========================================================
Site                 Behaviour
==================== ==========================================================
``read_hstack``      Before ``join`` / ``merge``, drop right columns whose
                     ``{col}{rsuffix}`` (default ``_right``) already exists on
                     the left. Two-way ``B`` → ``B_right`` is unchanged.
``to_pandas()``      Before ``join(how="outer")``, drop right columns already
                     present on the left. If the right frame is then empty,
                     join an empty frame so the index still aligns. Parameter
                     flows still use ``assign``.
==================== ==========================================================

Identity columns such as ``crsid`` or ``givenName`` often appear on more
than two sources. The first occurrence is kept. Later copies are not
suffixed again and are not merged in.

Inheriting across grain changes (``inherit.along``)
---------------------------------------------------

When a child interface inherits a parent whose ``output`` shares the
same primary index as its ``input``, omitting ``along`` stacks the
parent's ``input`` and ``output`` on that shared index. When the
parent's ``output`` changes grain (via ``explode``, ``pack``, singleton
``select``, or a different ``index``), lynguine raises ``ValueError``
unless the child names an explicit key morphism under ``inherit.along``
(CIP-0028):

* ``along: output`` promotes only the parent's ``output`` at its new
  index, stripping write-time reshape directives (``explode``,
  ``pack``, ``also_materialize``, ``omit_nested_keys``, and ``select``).
* ``along: {key: <foreign_key>}`` (with optional ``normalize:
  casefold`` and ``validate: many_to_one`` by default) promotes the
  parent's ``output`` on the left and merges the parent's ``input`` on
  ``<foreign_key>`` (``how: left``) on the right, raising
  ``MergeError`` if the parent key is non-unique. ``read_hstack``
  materialises ``<foreign_key>`` automatically when a right-hand
  parquet or YAML store holds that column on its index.
* ``along: input`` retains the parent's tall ``input`` grain and
  promotes a singleton parent ``output`` (``select:``) into
  ``constants``.
* ``along: pack`` promotes a legacy parent ``pack`` store as ``input``.

Non-writable parents detach ``pack``, ``cache``, ``series_cache``,
``parameter_cache``, ``global_cache``, ``writedata``, and ``writeseries``
across all ``inherit`` modes (and detach ``compute`` whenever ``along``
is set or ``output`` is ignored) so saving a child stage never writes
into its parent's cache or packed store. Declaring a child ``input``
whose grain differs from the inherited parent ``input`` (without
``ignore: [input]`` or ``on: <foreign_key>``) also raises ``ValueError``.

.. code-block:: yaml

   inherit:
     directory: .
     filename: 02_phrases.md
     along:
       key: unit_id

Inherit column projection (CIP-0033)
------------------------------------

An ``inherit`` edge composes the parent's stores into the child's
``input``. A deep chain would otherwise read every column of every
ancestor. Two mutually exclusive keys on the ``inherit`` block narrow
what the child reads:

* ``select_columns``: allow-list of inherited columns the child needs.
* ``ignore_columns``: everything except these names.

Names are those of the composed input, after parent ``rename_columns``.
Join keys are always kept. The projection does not apply to the child's
own ``input`` / ``cache`` / ``output``, or to inherited ``constants``
and ``parameters``.

.. code-block:: yaml

   inherit:
     directory: ../02_embed
     filename: _referia.yml
     select_columns: [Name, title, score]

Declaring both keys raises ``ValueError``. A requested name that appears
in no source raises and names the inherit edge.

See :meth:`lynguine.access.io.read_hstack`,
:class:`lynguine.config.interface.Interface`, and
:meth:`lynguine.assess.data.CustomDataFrame.to_pandas`.
Column types and mappings are covered in
:doc:`column_management`. Grain changes after inherit are covered in
:doc:`explode_pack`.

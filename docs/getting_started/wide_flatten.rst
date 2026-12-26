Wide flatten
============

CIP-0010 adds an opt-in access reshape: many tall rows become **one wide
row** whose column names incorporate the former index values
(``{index}{sep}{field}``). Directory allocation (CIP-000F) stays
one-row-per-file by default; wrap a multi-row source when a UI or
template wants a single data point.

Configuration sketch
--------------------

.. code-block:: yaml

   input:
     type: wide_flatten
     separator: "_"
     order: index_then_field   # or field_then_index
     index: root               # singleton label of the wide result
     columns:                  # optional field subset
       - title
       - complete
     specifications:
       type: yaml_directory
       # … tall multi-row source …

The wide row also carries ``flattenKeys`` (name configurable): the ordered
list of former index labels for Liquid ``{% for %}`` loops.

Editable scores: tall store first
---------------------------------

Prefer **Pattern A**: keep discovery and writable fields (e.g. ``complete``)
on the **tall** store; treat wide names as a view that resolves to
``(index, field)`` get/set. Save writes tall — no unflatten on the common
path.

**Pattern B** materialises ``type: wide_flatten`` as the working frame.
Use ``wide_unflatten`` only when you must rebuild tall from that snapshot.

Pivot tables are a different reshape
------------------------------------

``CustomDataFrame.pivot_table`` is a thin pandas wrapper. Aggregating
pivots (``sum``, ``mean``, and similar) are **lossy**. Treat the result
as a disposable presentation snapshot. Do not replace the tall store
with a pivoted frame for writable scores such as ``complete``. Prefer
Pattern A: tall store plus view get/set.

There is no YAML ``type: pivot`` and no write-path unpivot. CIP-0012
closed docs-only after finding no production caller that edits through
a pivot.

Nested vs outer ``compute:``
----------------------------

Nested ``compute:`` under ``specifications`` runs on the tall frame via
access ``finalize_data`` (thin). Assess-only features
(``column_args``, phase keys) belong on the assess path after load
(CIP-0011), not on the ``wide_flatten`` details block.

Further detail (patterns, helpers, release note) lives in the project
``README.md`` wide-flatten section.

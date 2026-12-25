Directory of files
==================

Directory readers allocate **one row per matched file**. Choose a typed
reader for the file format. Discovery is non-recursive unless you set
``recursive: true``. Field projection is opt-in with ``fields``.

Typed readers
-------------

====================== ============= ===========================
Type                   Default glob  Reader
====================== ============= ===========================
``yaml_directory``     ``*.yml``     YAML mappings
``json_directory``     ``*.json``    JSON mappings
``markdown_directory`` ``*.md``      Markdown (+ front matter)
``bibtex_directory``   ``*.bib``     BibTeX
``docx_directory``     ``*.docx``    Word documents
``directory``          ``*``         Plain / auto by extension
``meta_directory``     ``*``         Sidecar YAML meta files
``parquet_directory``  ``*.parquet`` Parquet tables (read-only)
====================== ============= ===========================

Shared options
--------------

Each ``source`` entry (or, for ``recursive`` / ``fields``, the top-level
details when omitted per source) accepts:

.. code-block:: yaml

   type: yaml_directory
   source:
     - directory: path/to/directory
       glob: "*.yml"
       regexp: "^cfg_.*\\.yml$"
       recursive: false
       include_start_directory: true
       exclude: []
       payload_field: records
       fields:
         - title
         - description
   store_fields:
     directory: sourceDirectory
     filename: sourceFilename
     root: sourceRoot

Defaults preserve existing behaviour:

* Omit ``recursive`` (or set ``false``) for flat globs only. ``**`` is
  meaningful only when ``recursive: true``.
* Omit ``fields`` for a full-document ``json_normalize``.
* Omit ``include_start_directory`` (or set ``true``) to keep matches in
  the source directory itself. Set ``false`` for descendants only.
* Omit ``exclude`` (or set ``[]``) to keep the full match set. After
  glob, ``regexp``, and ``include_start_directory``, listed patterns
  drop matches whose path relative to the source directory matches
  (``today/**`` omits that directory and its descendants).
* Inherited configs bind relative ``filename`` **or** ``glob`` specs to
  ``inherit.directory``, so a child under ``today/`` still discovers from
  the parent catalog root.
* Field projection applies to **mapping-valued** readers. Non-mapping
  payloads warn and yield nulls for the listed fields.
* Path confinement (allowed roots) still applies to every matched path.
  See :doc:`path_confinement`.
* ``payload_field`` (CIP-0036) wraps a file whose top level is a list as
  ``{payload_field: list}``, so the file is one row whose named cell
  holds the list. Mapping payloads are unchanged. Without
  ``payload_field``, a list payload raises and names the file and the
  key to set. That row is the shape :doc:`explode_pack` consumes.
* ``parquet_directory`` (CIP-0037) is read-only. Optional ``columns`` on
  a **source entry** projects each file at read time. Top-level
  ``columns`` keeps its usual meaning (columns to create when missing)
  and is not a projection. Array cells stay arrays. Writing a parquet
  table still uses ``type: parquet``.

List-valued volume files, then explode to paper rows:

.. code-block:: yaml

   input:
     type: yaml_directory
     index: sourceFilename
     source:
       - directory: files/citeproc
         glob: "*.yaml"
         payload_field: records
   output:
     type: parquet
     filename: papers.parquet
     index: id
     explode:
       field: records
       inherit: [sourceFilename]

Gather projected parquet tables from a primary run and variant folders:

.. code-block:: yaml

   input:
     type: parquet_directory
     index: sourceDirectory
     source:
       - directory: _data/corpus
         glob: codebook.parquet
         columns: [concern_centroids, benefit_centroids]
       - directory: _variants
         glob: "*/_data/corpus/codebook.parquet"
         columns: [concern_centroids, benefit_centroids]

Nested catalog example:

.. code-block:: yaml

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

To present directory rows as one wide data point instead of a multi-row
table, wrap the directory source in ``wide_flatten``. See
:doc:`wide_flatten` and the README ``wide_flatten`` section.

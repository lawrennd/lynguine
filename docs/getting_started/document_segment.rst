Segment documents into units
============================

CIP-0013 adds an access-stage document layer: open a PDF, DOCX, or
markdown file, choose (or recognise) a named strategy, and emit unit
dicts. Compute stays row-local. Grain change to one row per unit is
declared Access IO; see :doc:`explode_pack`.

Install the optional extra:

.. code-block:: bash

   pip install 'lynguine[documents]'

Readers
-------

``document_segment`` accepts ``reader: pdf`` (default), ``docx``, or
``markdown``. PDF and DOCX need the documents extra. Markdown uses the
core reader.

Path confinement for configured document paths follows
:doc:`path_confinement`. Pass ``root:`` when relative filenames sit
under a data directory.

``strategy: auto`` versus an explicit id
----------------------------------------

``strategy: auto`` lets the layout recogniser rank registered strategies
for the requested aspect and records ``recogniser_score`` /
``recogniser_rationale`` on each unit. Pass an explicit id when the
corpus layout is already known, or when you want to skip ranking.

A ``strategy:`` value that ends in ``.yml`` or ``.yaml`` is loaded as a
strategy file and registered under its ``id``.

Packaged strategies on ``main``:

* ``pub_dialogue.v1`` — PDF report ``body_chunks``
* ``socratic_markdown.v1`` — markdown ``body_chunks`` / ``dialogue_units``
* ``docx_chatbot.v1`` / ``docx_workshop.v1`` — DOCX ``dialogue_units``
* ``pmlr_references.v1`` — PDF ``references``
* ``labeled_kv_form.v1`` — PDF ``form_fields``
* ``academic_paper_front.v1`` — PDF ``paper_frontmatter``

Aspects
-------

``document_segment`` returns a list of unit dicts on the parent row
(``field: units``). Related helpers unwrap a single record:

* ``body_chunks`` — paragraph / section chunks
* ``dialogue_units`` — transcript turns
* ``references`` — also ``extract_references``; v1 keeps ``ref_raw``
* ``form_fields`` — also ``extract_form_fields``
* ``paper_frontmatter`` — also ``extract_paper_frontmatter``

Nested ``compute:`` versus top-level ``compute:``
-------------------------------------------------

Nested ``compute:`` under ``input:`` runs during
``CustomDataFrame.from_flow``. A top-level ``compute:`` list is the
assess pipeline and runs on ``compute.run_all`` after load.

Worked YAML lives under ``examples/document_segment/``. The default
flow is:

.. code-block:: yaml

   input:
     type: yaml
     filename: metadata.yml
     index: filename
     compute:
       - function: document_segment
         field: units
         row_args:
           path: filename
         args:
           strategy: auto
           aspect: body_chunks
           reader: pdf
           root: data
           on_sparse_text: error
           min_chunk_words: 40

   output:
     type: yaml
     filename: chunks.yml
     directory: out
     index: unit_id
     explode:
       field: units
       inherit:
         - filename
         - title

``output.explode`` writes one row per unit dict. Keys on the unit become
columns. Parent fields listed in ``inherit`` copy onto every child row.

Chrome filters
--------------

Body-chunk chrome filters default **off** (legacy parity with the
original pub-dialogue chunker). ``filter_chrome: true`` enables
``drop_duplicate_footers``, ``strip_running_headers``, and ``skip_toc``.
Each flag can also be set on its own.

Scan and sparse text
--------------------

Many corpora include scanned or image-heavy PDFs. v1 **detects** a
sparse or absent text layer. With ``on_sparse_text: error`` (the
default) ``document_segment`` raises ``SparseTextLayerError``.
``warn`` logs the same condition and yields no units; ``empty`` yields
no units without raising.

OCR is follow-on work. Pre-OCR a scan externally, then run the
text-layer path as a normal PDF.

Out of this page
----------------

Directory sugar ``type: pdf_directory``, a GROBID references strategy,
and ``lamd_talk.v1`` stay follow-on. Table-store plugins are
:doc:`io_plugins`. Remote fetch-then-read is :doc:`remote_materialise`.
Term redaction of text or PDF is :doc:`redact_terms`.

See also
--------

* :doc:`explode_pack` — explode unit lists to rows
* :doc:`redact_terms` — apply an explicit term list to text or PDF
* :doc:`installation` — ``lynguine[documents]``
* :doc:`../compute_framework` — access compute registry
* ``examples/document_segment/README.md`` — parity, override, chrome,
  and scan flows

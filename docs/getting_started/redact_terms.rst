Identify terms, then redact text or PDF
=======================================

CIP-001A separates **which identity strings to hide** from **where to
hide them**. A flow (or a caller) produces an explicit term list, then
applies that same list to plain text, to a PDF, or to both. The apply
step does not collect paper front matter or mail PII.

Install the documents extra for PDF apply:

.. code-block:: bash

   pip install 'lynguine[documents]'

RedactTerms
-----------

A term is a string, or a mapping with ``value`` and optional ``kind``,
``match``, and ``source``:

* ``kind`` — ``name``, ``email``, ``phone``, ``url``, ``other``, …
* ``match`` — ``whole_word`` (default for names) or ``literal`` (emails,
  URLs, and other exact strings)
* ``source`` — provenance such as ``contact_pii``, ``paper_frontmatter``,
  or ``manual``

``coerce_terms`` deduplicates by case-folded value and applies longest
phrases first.

Producers stay separate
-----------------------

Mail contact collect is ``collect_contact_pii_terms``. Document
structure extract (authors, emails) stays CIP-0013
(:doc:`document_segment`). A human-edited list is also a valid producer.
``redact_contact_pii`` remains a thin collect-then-apply wrapper.

Text apply
----------

.. code-block:: python

   from lynguine.util.redact import apply_redact_text, redact_text

   terms = [{"value": "Alice Example", "kind": "name"}]
   scrubbed = redact_text(paragraph, terms)
   outcome = apply_redact_text(paragraph, terms, expected_terms=True)

``redact_text`` returns the scrubbed string. ``apply_redact_text``
returns ``text``, ``matches``, and ``warnings``. Whole-word names leave
ordinary words intact: ``At`` does not rewrite ``Mathematics``.

PDF apply
---------

.. code-block:: python

   from lynguine.access.documents import redact_pdf

   result = redact_pdf(
       "paper.pdf",
       "paper_redacted.pdf",
       terms,
       pages=[0],
       expected_terms=True,
   )

``redact_pdf`` needs only a source path, a destination path, and the
term list. It boxes ``whole_word`` terms from PDF word tokens, so ``At``
does not black letters inside ``Mathematics``. Literal terms such as
emails still use substring search. ``pages`` is a 0-based page window;
``max_pages`` limits the scan when ``pages`` is omitted.

Visible failures
----------------

Empty terms with ``expected_terms=False`` copy or leave the text
unchanged and return no warning. Empty terms with
``expected_terms=True``, or a non-empty list that matches nothing,
return a ``warnings`` entry. The output file or string is still
written, so a caller that ignores ``warnings`` can still ship identity
strings; the payload is the explicit signal.

Mail siding checks that look for leftover names after extract scrubbing
stay on ``audit_extract_anonymisation``.

Out of this page
----------------

OCR of scanned PDFs, layout-aware affiliation wipe without terms, and
referia review wiring stay follow-on. Document unit extract is
:doc:`document_segment`.

See also
--------

* :doc:`document_segment` — PDF / DOCX / markdown into unit dicts
* :doc:`installation` — ``lynguine[documents]``
* :doc:`path_confinement` — allowed roots for configured paths

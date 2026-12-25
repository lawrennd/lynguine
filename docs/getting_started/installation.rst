Installation Guide
==================

This guide will walk you through the process of installing lynguine.

Prerequisites
-------------

Ensure you have Python 3.11 or later installed on your system. You can download Python from `python.org <https://www.python.org/downloads/>`_.

lynguine requires ``pandas>=2.3.0,<4``. pandas 2.3 and 3.x are both
supported. Store string columns stay ``object`` with ``None`` for
missing cells; see :doc:`store_loading`.

Installing lynguine
-------------------

lynguine can be installed using pip. Run the following command:

.. code-block:: bash

    pip install lynguine

The core install covers local YAML, Markdown, CSV, Excel, BibTeX and fake-data
flows. Other sources need an optional extra; combine several with commas, for
example ``pip install 'lynguine[gsheets,parquet]'``.

``gsheets``
    Google Sheets read/write (``type: gsheet``). Without it, gsheet flows raise
    ``ImportError`` naming the extra.
``server``
    HTTP client (``lynguine.client.ServerClient``, ``requests``) for server mode.
``documents``
    PDF and Word document readers (PyMuPDF, python-docx).
``parquet``
    Parquet stores (``type: parquet``, pyarrow).
``keychain``
    OS keyring storage for the credential master key.
``fake``
    ``mimesis`` for ``type: fake``. It is currently also a core dependency;
    declare the extra if you rely on fake data.

Alternatively, if you are installing from source:

.. code-block:: bash

    git clone https://github.com/lawrennd/lynguine.git
    cd lynguine
    pip install .

Verify the installation:

.. code-block:: bash

    python -c "import lynguine; print(lynguine.__version__)"

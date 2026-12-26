lynguine.access
===============

The `access` module provides functionality for accessing data from various sources, including local files, web resources, and databases.

.. toctree::
   :maxdepth: 1

IO Module
---------

``lynguine.access.io`` is the public access facade (CIP-0030). Callers keep
importing ``read_data``, ``write_data``, format readers, and directory
helpers from this module. Flow dispatch stays here. Format leaves, directory
globs, and stack/reshape operators live in internal modules that the facade
re-exports.

.. automodule:: lynguine.access.io
   :members:
   :undoc-members:
   :show-inheritance:

Internal access modules (CIP-0030)
----------------------------------

These modules implement the facade. Import the public names from
``lynguine.access.io``.

.. automodule:: lynguine.access._yaml_markdown
   :members:
   :undoc-members:
   :show-inheritance:

.. automodule:: lynguine.access._tabular
   :members:
   :undoc-members:
   :show-inheritance:

.. automodule:: lynguine.access._bibtex_tex
   :members:
   :undoc-members:
   :show-inheritance:

.. automodule:: lynguine.access._gsheet
   :members:
   :undoc-members:
   :show-inheritance:

.. automodule:: lynguine.access._directory
   :members:
   :undoc-members:
   :show-inheritance:

.. automodule:: lynguine.access._stack
   :members:
   :undoc-members:
   :show-inheritance:

IO Types (CIP-0019)
-------------------

.. automodule:: lynguine.access.io_types
   :members:
   :undoc-members:
   :show-inheritance:

Download Module
---------------

.. automodule:: lynguine.access.download
   :members:
   :undoc-members:
   :show-inheritance:

Named flows (CIP-0027)
----------------------

.. automodule:: lynguine.flow.registry
   :members:
   :undoc-members:
   :show-inheritance:

Remote Types (CIP-0038)
-----------------------

.. automodule:: lynguine.access.remote_types
   :members:
   :undoc-members:
   :show-inheritance:

Path confinement (CIP-000A)
---------------------------

.. automodule:: lynguine.access.paths
   :members:
   :undoc-members:
   :show-inheritance:

PDF redaction (CIP-001A)
------------------------

.. automodule:: lynguine.access.documents.redact_pdf
   :members:
   :undoc-members:
   :show-inheritance:
 
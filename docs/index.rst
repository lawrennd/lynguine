Welcome to Lynguine Documentation
=================================

.. toctree::
   :maxdepth: 2
   :caption: Contents:

Overview
--------

Lynguine is a Python library for data-oriented architecture (DOA), providing capabilities for managing data flows, accessing various data sources, and applying computations to data. Lynguine follows the access-assess-address pattern, with modules that handle different aspects of data processing.

Key Features
------------

* Data-oriented architecture framework
* Interface definitions for input/output flows
* Support for various file formats (CSV, JSON, YAML, Excel, etc.)
* Computing capabilities with function mapping
* Series-based data manipulation
* Custom DataFrame extensions

Getting Started
---------------

.. toctree::
   :maxdepth: 1

   getting_started/installation
   getting_started/quickstart
   getting_started/column_management
   getting_started/stacking
   getting_started/directory_sources
   getting_started/remote_materialise
   getting_started/path_confinement
   getting_started/explode_pack
   getting_started/document_segment
   getting_started/redact_terms
   getting_started/wide_flatten
   getting_started/store_loading
   getting_started/io_plugins
   getting_started/examples
   compute_framework

Modules Documentation
---------------------

.. toctree::
   :maxdepth: 2

   modules/lynguine.access
   modules/lynguine.assess
   modules/lynguine.config
   modules/lynguine.util

Credentials (optional)
----------------------

Named secrets for authenticated sources. Local file flows do not need this.

.. toctree::
   :maxdepth: 1

   security/index

Server Mode (experimental)
--------------------------

Keeps lynguine loaded for repeated subprocess calls. CIP-0008 is still Proposed; this is not the default path.

.. toctree::
   :maxdepth: 1

   server_mode/index

Contributing
------------

.. toctree::
   :maxdepth: 1

   contributing/guide
   contributing/style_guide
   contributing/setup
   contributing/testing

Indices and Tables
==================

* :ref:`genindex`
* :ref:`modindex`
* :ref:`search`

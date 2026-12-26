lynguine.assess
===============

The `assess` module provides functionality for processing and analysing data, including custom DataFrame implementations and computation capabilities.

.. toctree::
   :maxdepth: 1

Data Module
-----------

``lynguine.assess.data`` is the public assess facade (CIP-0030). Callers keep
importing ``CustomDataFrame``, ``DataObject``, and ``Accessor`` from this
module. Store mutators and ``from_flow`` stay on the facade.
``CustomDataFrame.from_flow`` loads stores and attaches ``Compute``; it does
not run the compute pipeline. Stage helpers for that load live in
``lynguine.assess.flow_loader``.

.. automodule:: lynguine.assess.data
   :members:
   :undoc-members:
   :show-inheritance:

Internal assess modules (CIP-0030)
----------------------------------

These modules implement the facade. Import the public names from
``lynguine.assess.data``.

.. automodule:: lynguine.assess.base
   :members:
   :undoc-members:
   :show-inheritance:

.. automodule:: lynguine.assess.views
   :members:
   :undoc-members:
   :show-inheritance:

.. automodule:: lynguine.assess.flow_loader
   :members:
   :undoc-members:
   :show-inheritance:

Compute Module
--------------

.. automodule:: lynguine.assess.compute
   :members:
   :undoc-members:
   :show-inheritance:

Display Module
--------------

.. automodule:: lynguine.assess.display
   :members:
   :undoc-members:
   :show-inheritance: 
Quick Start Guide
=================

Install lynguine, then load a small local table through an interface YAML flow.

Creating a CustomDataFrame from a flow
--------------------------------------

.. code-block:: python

    import datetime

    from lynguine.config.interface import Interface
    from lynguine.assess.data import CustomDataFrame

    interface = Interface.from_yaml("""
    input:
      type: local
      index: name
      data:
        - name: Ada
          score: 1
        - name: Alan
          score: 2
      compute:
        - field: accessDate
          function: render_liquid
          args:
            template: "{{ date }}"
            date: "{{ run_date }}"
    """)

    data = CustomDataFrame.from_flow(interface, run_date=datetime.date.today())
    print(data)

``render_liquid`` is a registered compute function. It adds an ``accessDate`` column while the table is loaded. Your program supplies the date as ``run_date``; lynguine does not read the clock.

Exploring further
-----------------

* :doc:`examples` — BibTeX write/read and the same local-flow pattern
* :doc:`column_management` — adding and typing columns
* :doc:`stacking` — ``hstack`` / ``vstack``
* :doc:`directory_sources` — one row per file
* :doc:`remote_materialise` — fetch a remote file, then read it
* :doc:`named_flows` — publish and subscribe named flows
* :doc:`path_confinement` — allowed roots for configured paths
* :doc:`explode_pack` — explode lists to rows and pack columns
* :doc:`document_segment` — PDF / DOCX / markdown into unit dicts
* :doc:`redact_terms` — identify redaction terms, then apply to text or PDF
* :doc:`store_loading` — YAML, gzip, parquet, and store dtypes

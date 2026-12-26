Named flow publish and subscribe
================================

An ``Interface`` can name an output so another process can subscribe to
it without sharing a filename by convention. This is CIP-0027. The
registry is a directory of YAML bindings, not a message broker.

Publish on the writer
---------------------

.. code-block:: yaml

   output:
     type: yaml
     filename: notes.yml
     directory: _notes
     publish:
       name: talk.notes

``publish.name`` is a dotted identifier such as ``talk.notes``. Path
separators are rejected. ``to_flow`` writes the store first, then
records the current ``directory`` / ``filename`` binding.

Subscribe on the reader
-----------------------

.. code-block:: yaml

   input:
     type: yaml
     index: id
     remote:
       type: flow
       name: talk.notes

``from_flow`` resolves ``remote.type: flow`` before the local read. If
``directory`` / ``filename`` are omitted, they are filled from the
binding. If they are present and differ from the binding, the flow
fails and names both paths.

``flow`` is a reserved builtin ``remote.type`` beside ``url``,
``github``, and ``data_resources``. Plugins cannot register ``flow``.

Registry
--------

The default store is ``~/.lynguine/flows``. Override it with Context
``flow_registry`` or the environment variable
``LYNGUINE_FLOW_REGISTRY``. Each name is one inspectable YAML file.

.. code-block:: python

   from lynguine.flow.registry import FlowRegistry

   registry = FlowRegistry.from_context()
   registry.register_interface(interface)

``register_interface`` validates publish names and binds subscribed
inputs. It does not publish outputs: the bytes may not exist yet.
Loading an ``Interface`` or calling ``from_flow`` does not register.

Client contract (lamd CIP-0006)
-------------------------------

Lamd generate writes ``publish`` / ``remote.type: flow`` into the
interface. Execute calls ``register_interface``, then the existing
``from_flow`` / compute / ``to_flow`` path. Lynguine owns the registry;
clients consume it.

Interfaces without ``publish`` or ``remote.type: flow`` behave as they
did before this CIP.

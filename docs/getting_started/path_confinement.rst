Path confinement
================

Lynguine confines configured and caller-supplied paths to an explicit
allowed root. Primitive ``*_file`` helpers still open the path they are
given. Flow entry points apply the jail.

This is CIP-000A, with the trusted-caller contract recorded in CIP-000D.

Default jail
------------

``Interface.from_file`` uses the interface ``directory`` as the default
allowed root: the same directory already used to join the config file.
Access-stage ``input``, ``output``, ``cache``, and ``constants`` paths
resolve under the interface's roots. ``from_flow`` copies those roots
onto each item and **strips** YAML ``allowed_roots`` /
``unbounded_paths``, so a config file cannot enlarge the jail.

An absolute path outside that directory, for example ``/tmp/foo.yml``
named from a project interface, raises
``lynguine.access.paths.PathEscapeError``. The error names the rejected
path and the allowed roots.

.. code-block:: python

   from lynguine.config.interface import Interface

   interface = Interface.from_file(
       user_file="_lynguine.yml",
       directory=".",
   )

Shared directories
------------------

A ``constants`` store in a sibling tree is allowed when the **caller**
lists that directory in ``allowed_roots``. YAML cannot add the extra
root.

.. code-block:: python

   interface = Interface.from_file(
       user_file="_lynguine.yml",
       directory=str(review),
       allowed_roots=[str(review), str(shared)],
   )

``inherit.directory`` is a trusted config mechanism. The inherit
directory and the parent's roots are unioned into the child. Relative
inherited ``filename`` specs bind to ``inherit.directory``. Paths that
appear only inside YAML and sit outside those roots still raise
``PathEscapeError``.

HTTP and session loads
----------------------

Server and session entry points load YAML with
``Interface.from_cwd_file``. Request-controlled names join to
``os.getcwd()``. ``SessionManager.create_session`` resolves
``interface_file`` under the roots captured at manager construction
(process cwd unless the operator passes ``allowed_roots``). The request
``directory`` is resolved under those roots. HTTP ``create_session``
refuses ``unbounded_paths``. HTTP inherit outside the process working
directory raises ``PathEscapeError``.

Explicit opt-out
----------------

A trusted local caller that needs unbounded paths passes
``allowed_roots=None`` or ``unbounded_paths=True`` at the flow entry
point. Operator and CLI code that must load an interface outside the
session jail uses ``SessionManager.create_session_unbounded``. That
choice is greppable. It is not the session-manager default.

Trusted-caller primitives
-------------------------

``read_yaml_file``, ``read_json_file``, and the other ``*_file`` helpers
in ``lynguine.access.io`` open the path they are given. They do not
apply ``allowed_roots``. Untrusted or config-supplied names belong at
``extract_full_filename``, ``from_file``, ``from_cwd_file``, or
``SessionManager``, then the primitive.

That contract is documented on the helpers themselves. Static analysis
may still flag those ``open()`` sites. The recorded rationale is:
trusted-caller I/O; confinement already ran at the flow boundary
(CIP-000D).

Remote caches
-------------

``remote:`` materialise writes under the item ``directory``, resolved
with the same jail. See :doc:`remote_materialise`.

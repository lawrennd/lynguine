Remote materialise, then local read
===================================

An interface item can declare an optional ``remote:`` block. When that
block is present, ``CustomDataFrame.from_flow`` **materialises** a local
cache as an access-stage step, then reads the cache with the item's
existing ``type:``. When ``remote:`` is absent, the flow reads local
files and live readers as before.

This is CIP-0009. Fetch happens because the configuration names it.
A ``filename`` that happens to look like a URL stays a local path.

``remote:`` and ``source:``
---------------------------

Directory discovery uses CIP-000F ``source:`` lists (``directory``,
``glob``, ``recursive``). Remote fetch uses ``remote:``. The two keys
compose on one item:

.. code-block:: yaml

   input:
     type: yaml_directory
     remote:
       type: github
       url: https://github.com/example/allocations.git
       refresh: false
     directory: .lynguine-cache/alloc-repo
     source:
       - directory: .
         glob: "**/*_lynguine.yml"
         recursive: true

Flow order is: materialise ``remote:``, then directory ``source:``
discovery and the ``type:`` read, under the confined cache root
(:doc:`path_confinement`).

A leftover mapping ``source: {type: url}`` or ``source: {type: github}``
raises and names ``remote:`` as the replacement.

URL fetch, then YAML read
-------------------------

``filename`` and ``directory`` remain the local path ``read_data`` uses.
``remote`` describes how that path is filled.

.. code-block:: yaml

   input:
     type: yaml
     filename: candidates.yml
     directory: .lynguine-cache/candidates
     index: Name
     remote:
       type: url
       url: https://example.org/lists/candidates.yml
       license: "See source site terms."
       refresh: false

``remote.type: url`` requires ``filename`` on the item. The download
writes ``directory`` / ``filename``. If that file already exists and
``refresh`` is false (the default), the fetch is skipped.

Git clone, then CSV read
------------------------

.. code-block:: yaml

   input:
     type: csv
     filename: data/candidates.csv
     directory: .lynguine-cache/alloc-repo
     index: Name
     remote:
       type: github
       url: https://github.com/example/allocations.git
       credential: github_token
       refresh: false

For Git, the clone root is ``directory``, and ``filename`` is relative
to that clone. If ``directory/.git`` already exists and ``refresh`` is
false, the clone is kept. ``remote.credential`` names a CIP-0005 key.
Lynguine looks up that secret and embeds it as the HTTPS Git token.
Tokens stay out of YAML. See :doc:`../security/index`.

Authorisation
-------------

Licence text, details, and citation on the ``remote:`` block drive an
explicit prompt before the fetch. Non-interactive runs set
``overide_manual_authorize: true`` on the interface (the existing
download spelling). A refused prompt fails the flow.

Failed fetches raise ``ValueError`` naming ``remote.type``, the URL, and
the underlying error. The input frame is left unloaded.

Live readers stay live
----------------------

Google Sheets (``type: gsheet``) and CIP-0019 plugin types (``trello``,
``imap``, …) read at access time. They do not use ``remote:``. A live
API that should become a table is a reader. A file or Git tree that
should land on disk first is a ``remote:`` materialise.

.. code-block:: yaml

   input:
     type: gsheet
     key: "spreadsheet-id"
     sheet: "Candidates"
     index: Name

Maildir trees filled by an external syncer (offlineimap, mbsync) can
still be operator-run. Lynguine then reads the local tree with
``type: maildir`` or ``type: mu``. A plugin may also register a
file-producing ``remote.type`` (CIP-0038) so the same sync runs as an
access-stage step when the flow names it.

Plugin remotes
--------------

CIP-0038 adds ``register_remote_type``, the materialise sibling of
CIP-0019 ``register_io_type``. Importing the plugin (``plugins:``)
registers the name. Builtin remotes stay reserved.

.. code-block:: python

   from lynguine.access.download import register_remote_type

   def materialise_offlineimap(item, remote, interface=None, prompt=None):
       # Sync files into the confined cache, then return the local path.
       return item["directory"]

   register_remote_type("offlineimap", materialise=materialise_offlineimap)

.. code-block:: yaml

   plugins:
     - lynguine_maildir

   input:
     type: mu
     query: "maildir:/cam/INBOX"
     remote:
       type: offlineimap
       account: cam
       config: ~/lawrennd/offlineimap/offlineimaprc
       maildir: ~/lawrennd/offlineimap/Maildir
       refresh: true
       mu_index: true

Live ``type: imap`` stays a reader. Do not use ``remote.type: imap``.

Catalogue expand (``data_resources``)
-------------------------------------

``remote.type: data_resources`` expands one named dataset from a pods
catalogue into files under the item ``directory``, then the local
``type:`` reads those files. ``remote.catalogue`` is either a path to
``data_resources.json`` already on disk, or a mapping with its own
``directory``, ``filename``, and ``remote:`` so the catalogue is fetched
first.

.. code-block:: yaml

   input:
     type: csv
     filename: steps-bmi-data.csv
     directory: .lynguine-cache/bmi_steps
     index:
       type: row_number
     remote:
       type: data_resources
       name: bmi_steps
       catalogue:
         directory: .lynguine-cache/pods-catalogue
         filename: data_resources.json
         remote:
           type: url
           url: https://example.org/data_resources.json

Each stage has its own ``refresh``. Catalogue paths stay inside the
same allowed roots as other configured files.

Cache skip and refresh
----------------------

``data_exists`` for a remoted item means the local cache is present or
the fetch succeeded. Set ``refresh: true`` on the ``remote:`` block to
fetch again.

Builtin ``remote.type`` values are ``url``, ``github``, and
``data_resources``. Plugins may register further names
(``register_remote_type``). An unknown type raises and lists known names.

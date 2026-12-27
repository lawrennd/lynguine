"""Access layer: readers, writers and path confinement."""

from .._lazy import attach

# The submodules that ``import lynguine`` used to load eagerly (CIP-0041).
__getattr__, __dir__ = attach(
    __name__,
    {
        "io": "lynguine.access.io",
        "io_types": "lynguine.access.io_types",
        "paths": "lynguine.access.paths",
        "yaml_load": "lynguine.access.yaml_load",
    },
)

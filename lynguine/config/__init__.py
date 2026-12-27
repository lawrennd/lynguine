"""Configuration layer: contexts and interfaces."""

from .._lazy import attach

# The submodules that ``import lynguine`` used to load eagerly (CIP-0041).
__getattr__, __dir__ = attach(
    __name__,
    {
        "context": "lynguine.config.context",
        "interface": "lynguine.config.interface",
    },
)

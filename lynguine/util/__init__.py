"""Shared utilities."""

from .._lazy import attach

# The submodules that ``import lynguine`` used to load eagerly (CIP-0041).
__getattr__, __dir__ = attach(
    __name__,
    {
        "dataframe": "lynguine.util.dataframe",
        "files": "lynguine.util.files",
        "html": "lynguine.util.html",
        "misc": "lynguine.util.misc",
        "talk": "lynguine.util.talk",
        "tex": "lynguine.util.tex",
        "yaml": "lynguine.util.yaml",
    },
)

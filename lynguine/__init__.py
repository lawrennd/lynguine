# Version is the single source of truth for the package version
# This should match the version in pyproject.toml
__version__ = "0.2.0"

from ._lazy import attach

# Submodules load on first use, so that ``import lynguine.config.interface``
# does not pull in pandas (CIP-0041).
__getattr__, __dir__ = attach(
    __name__,
    {
        "access": "lynguine.access",
        "config": "lynguine.config",
        "log": "lynguine.log",
        "security": "lynguine.security",
        "util": "lynguine.util",
        "context": "lynguine.config.context",
        "interface": "lynguine.config.interface",
        "io": "lynguine.access.io",
        "files": "lynguine.util.files",
        "html": "lynguine.util.html",
        "misc": "lynguine.util.misc",
        "talk": "lynguine.util.talk",
        "tex": "lynguine.util.tex",
        "yaml": "lynguine.util.yaml",
    },
)

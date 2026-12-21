"""Allow ``python -m lynguine.security`` to run the credentials CLI."""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())

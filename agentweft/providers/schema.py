"""prints the connectors file's JSON Schema, and keeps every name of
`connector_schema` importable from here. nothing `python -m` loads before
it runs this file (the package's own imports) imports this one, so it runs
fresh rather than as a module already loaded; the readers that do import it
(runner/models.py, clients/schema.py, conformance/schema.py) are not on that
chain."""
import sys

from .connector_schema import *  # noqa: F401,F403
from .connector_schema import text

if __name__ == "__main__":
    sys.stdout.write(text() + "\n")

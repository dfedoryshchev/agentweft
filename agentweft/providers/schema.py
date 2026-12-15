"""prints the connectors file's JSON Schema, and keeps every name of
`connector_schema` importable from here. the package imports that module,
never this one, so `python -m agentweft.providers.schema` runs this file
fresh rather than one already loaded."""
import sys

from .connector_schema import *  # noqa: F401,F403
from .connector_schema import text

if __name__ == "__main__":
    sys.stdout.write(text() + "\n")

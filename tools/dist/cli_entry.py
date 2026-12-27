"""Entry point for the frozen console executable."""

import sys
from io import TextIOWrapper

from dafree.cli.main import main

if __name__ == "__main__":
    if sys.platform == "win32":
        # Redirected Windows streams otherwise use the active ANSI code page.
        for stream in (sys.stdout, sys.stderr):
            if isinstance(stream, TextIOWrapper) and not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors=stream.errors)
    raise SystemExit(main())

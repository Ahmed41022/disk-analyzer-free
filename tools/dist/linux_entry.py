"""Dispatch the two native Linux launchers using their shared archive."""

import sys
from pathlib import Path

from dafree.cli.main import main as cli_main
from tools.dist.gui_entry import main as gui_main

if __name__ == "__main__":
    main = cli_main if Path(sys.executable).name == "dafree" else gui_main
    raise SystemExit(main())

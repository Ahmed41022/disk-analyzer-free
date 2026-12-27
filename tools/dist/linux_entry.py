"""Dispatch the two native Linux launchers using their shared archive."""

import os
import sys
from collections.abc import MutableMapping
from pathlib import Path

from dafree.cli.main import main as cli_main
from tools.dist.gui_entry import main as gui_main


def restore_library_path(environment: MutableMapping[str, str]) -> None:
    """Undo the bootloader's library path so other programs load their own libraries.

    The dynamic linker read the variable at startup, so this process keeps using the bundle.
    """
    original = environment.pop("LD_LIBRARY_PATH_ORIG", None)
    if original is None:
        environment.pop("LD_LIBRARY_PATH", None)
    else:
        environment["LD_LIBRARY_PATH"] = original


if __name__ == "__main__":
    restore_library_path(os.environ)
    main = cli_main if Path(sys.executable).name == "dafree" else gui_main
    raise SystemExit(main())

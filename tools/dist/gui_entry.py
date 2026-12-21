"""Console-enabled PyInstaller entry point for the GUI and scheduled scans."""

import sys

from dafree.cli.main import main as cli_main
from dafree.gui.app import main as gui_main


def main(argv: list[str] | None = None) -> int:
    """Allow installed scheduler jobs to run without opening a window."""
    args = sys.argv[1:] if argv is None else argv
    command = args[1:] if args[:1] == ["--portable"] else args
    if command[:2] == ["schedule", "run"]:
        return cli_main(args)
    return gui_main(args)


if __name__ == "__main__":
    raise SystemExit(main())

"""Install the bundled command-line launcher from a macOS application."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PySide6.QtWidgets import QMessageBox, QWidget

from dafree.i18n import _

# The source path is passed as an argument and quoted by AppleScript.
_INSTALL_SCRIPT = r"""on run argv
    set sourcePath to item 1 of argv
    set commandText to "set -e; " & ¬
        "for parent in /usr /usr/local /usr/local/bin; do " & ¬
        "if [ -L \"$parent\" ]; then exit 1; fi; " & ¬
        "if [ ! -d \"$parent\" ]; then /bin/mkdir \"$parent\"; fi; " & ¬
        "if [ -L \"$parent\" ] || [ ! -d \"$parent\" ]; then exit 1; fi; done; " & ¬
        "if [ -e /usr/local/bin/dafree ] || [ -L /usr/local/bin/dafree ]; " & ¬
        "then exit 1; fi; /bin/ln -s -h " & quoted form of sourcePath & " /usr/local/bin/"
    do shell script commandText with administrator privileges
end run
"""


def bundled_cli() -> Path | None:
    """Return the sibling launcher only inside a frozen macOS app bundle."""
    if sys.platform != "darwin" or not getattr(sys, "frozen", False):
        return None
    executable = Path(sys.executable).resolve()
    directory = executable.parent
    if (
        directory.name != "MacOS"
        or directory.parent.name != "Contents"
        or directory.parent.parent.suffix != ".app"
    ):
        return None
    cli = directory / "dafree"
    return cli if cli.is_file() and not cli.is_symlink() else None


def install_command_line_tool(parent: QWidget) -> None:
    """Ask before creating a system-wide symlink and let macOS authorize it."""
    cli = bundled_cli()
    if cli is None:
        return
    if cli.is_relative_to("/Volumes") or "AppTranslocation" in cli.parts:
        QMessageBox.warning(
            parent,
            _("Install command-line tool"),
            _("Move the app to Applications before installing the command-line tool."),
        )
        return
    choice = QMessageBox.question(
        parent,
        _("Install command-line tool"),
        _("Create /usr/local/bin/dafree pointing to the command-line tool in this app?"),
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
        QMessageBox.StandardButton.Cancel,
    )
    if choice != QMessageBox.StandardButton.Yes:
        return
    try:
        result = subprocess.run(  # noqa: S603 -- fixed osascript and a separate path argument.
            ["/usr/bin/osascript", "-e", _INSTALL_SCRIPT, str(cli)],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        result = None
    if result is not None and (result.returncode == 0 or "(-128)" in result.stderr):
        return
    QMessageBox.warning(
        parent,
        _("Install command-line tool"),
        _(
            "The command-line tool could not be installed. "
            "Check whether /usr/local/bin/dafree already exists."
        ),
    )

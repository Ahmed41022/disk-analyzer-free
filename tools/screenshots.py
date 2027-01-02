"""Render the documentation screenshots from generated files, without a visible window."""

import argparse
import os
import shutil
import sys
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, QTimer
from PySide6.QtWidgets import QAbstractItemView, QWidget

from dafree import api
from dafree.gui.app import build_app
from dafree.gui.dialogs.delete_dialog import DeleteDialog
from dafree.gui.dialogs.scan_dialog import ScanDialog
from dafree.gui.main_window import MainWindow
from dafree.gui.theme.palette import Theme, apply_palette
from dafree.gui.views.compare_tab import CompareTab
from dafree.gui.views.dupes_tab import DuplicatesTab
from dafree.gui.views.find_tab import FindTab
from dafree.gui.views.tree_tab import TreeTab
from dafree.gui.views.treemap_tab import TreemapTab
from dafree.paths import AppPaths
from dafree.settings import Settings

if sys.platform == "win32":
    from tools.gen_fixtures import _mark_sparse

MEGABYTE = 1 << 20
WINDOW = (1280, 800)
TABS = (
    "tree",
    "treemap",
    "charts",
    "top",
    "types",
    "age",
    "find",
    "duplicates",
    "empty",
    "compare",
    "issues",
)
THEMES: tuple[Theme, ...] = ("light", "dark")
# Folder, name, size in MiB and age in days. Sizes are sparse, so little disk space is used.
FILES = (
    ("Videos/Holiday 2025", "Beach day.mp4", 3840, 420),
    ("Videos/Holiday 2025", "Mountain hike.mp4", 2650, 415),
    ("Videos/Holiday 2025", "Old town.mov", 1720, 410),
    ("Videos/Screen recordings", "Demo take 1.mkv", 890, 60),
    ("Videos/Screen recordings", "Demo take 2.mkv", 910, 59),
    ("Photos/2024", "Birthday.raw", 310, 700),
    ("Photos/2024", "Garden.raw", 295, 650),
    ("Photos/2025", "Harbour.raw", 330, 300),
    ("Photos/2025", "Night sky.raw", 345, 280),
    ("Photos/2025", "Portrait.jpg", 14, 200),
    ("Music/Live", "Concert.flac", 620, 900),
    ("Music/Live", "Encore.flac", 180, 900),
    ("Backups", "laptop-2024.tar", 5200, 800),
    ("Backups", "phone-2025.zip", 2100, 150),
    ("Projects/website/node_modules/toolkit", "bundle.js", 46, 25),
    ("Projects/website/build", "site.zip", 120, 20),
    ("Projects/game/assets", "textures.pak", 1450, 35),
    ("Projects/game/build", "game.iso", 2300, 12),
    ("Documents", "Tax 2025.pdf", 18, 90),
    ("Documents", "Thesis.docx", 32, 1100),
    ("Downloads", "linux-installer.iso", 4700, 45),
    ("Downloads", "dataset.csv", 980, 10),
    ("Downloads", "fonts.zip", 75, 3),
)
DUPLICATES = (("Photos/2025", "Sunset.jpg"), ("Downloads", "Sunset copy.jpg"))
GIGABYTE = 1 << 30
MOUNTS = ("C:\\", "D:\\") if sys.platform == "win32" else ("/", "/data")
VOLUMES = [
    api.VolumeInfo(MOUNTS[0], label="System", total=475 * GIGABYTE, free=63 * GIGABYTE),
    api.VolumeInfo(MOUNTS[1], label="Data", total=931 * GIGABYTE, free=310 * GIGABYTE),
]
EMPTY_FOLDERS = ("Documents/Drafts", "Projects/game/logs", "Music/Playlists")


def _present[T](value: T | None) -> T:
    if value is None:
        raise RuntimeError("the window has no scan result")
    return value


def _write(path: Path, size: int, days: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        if sys.platform == "win32":
            _mark_sparse(stream)
            # Python's truncate() writes every zero on Windows, which fills the disk.
            stream.seek(size - 1)
            stream.write(b"\0")
        else:
            stream.truncate(size)
    _age(path, days)


def _age(path: Path, days: int) -> None:
    modified = datetime.now().timestamp() - days * 86_400
    os.utime(path, (modified, modified))


def _create_files(root: Path, *, earlier: bool) -> None:
    """Create the folder as it was a month ago, or add what has changed since then."""
    month = 30
    for folder, name, size, days in FILES:
        if (days > month) is earlier:
            _write(root / folder / name, size * MEGABYTE, days)
    if earlier:
        _write(root / "Downloads" / "old-installer.iso", 1900 * MEGABYTE, 400)
        return
    (root / "Downloads" / "old-installer.iso").unlink()
    photo = os.urandom(6 * MEGABYTE)
    for folder, name in DUPLICATES:
        (root / folder / name).write_bytes(photo)
        _age(root / folder / name, 14)
    for folder in EMPTY_FOLDERS:
        (root / folder).mkdir(parents=True)
    (root / "Documents" / "notes.txt").touch()


class _Studio:
    """Own one real window and save pictures of its current state."""

    def __init__(self, root: Path, out: Path, profile: Path) -> None:
        self.root, self.out = root, out
        # The window shows the snapshot folder, so keep its name free of temporary paths.
        paths = AppPaths(*(profile / name for name in ("config", "data", "logs", "snaps")), False)
        for path in (paths.config, paths.data, paths.logs, paths.snapshots):
            path.mkdir(parents=True)
        self.settings = Settings(locale="en_US")
        self.app = build_app([], paths, self.settings)
        # The app logs uncaught errors; this tool has to report them and fail.
        sys.excepthook = sys.__excepthook__
        _create_files(root, earlier=True)
        self.snapshot = paths.snapshots / "Last month.dafsnap"
        api.save_snapshot(api.scan(api.ScanRequest([root])).tree, self.snapshot, overwrite=False)
        _create_files(root, earlier=False)
        self.window = MainWindow(
            paths=paths, settings=self.settings, volume_provider=lambda: VOLUMES
        )
        self.window.resize(*WINDOW)
        self.window.show()
        self.window.start_scan(api.ScanRequest([root]))
        self.wait(lambda: self.window._completed_tree is not None)

    def settle(self, milliseconds: int = 400) -> None:
        # QApplication.quit() would close the window that is being drawn.
        loop = QEventLoop()
        QTimer.singleShot(milliseconds, loop.quit)
        loop.exec()

    def wait(self, ready: Callable[[], bool], seconds: float = 30) -> None:
        """Process events until background work is finished and drawn."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.settle(50)
            if ready() and not self.window.runner.busy and not self.window.volumes.loading:
                self.settle()
                return
        raise TimeoutError("the window did not become ready")

    def save(self, widget: QWidget, name: str, theme: str) -> None:
        path = self.out / f"{name}-{theme}.png"
        if not widget.grab().save(str(path)):
            raise OSError(f"could not write {path}")

    def prepare(self, key: str) -> None:
        """Open a tab and give it something useful to show."""
        window, tree = self.window, _present(self.window._completed_tree)
        if key == "find":
            window.show_find(tree, tree.roots()[0], "size>1GB")
        else:
            window.show_tab(key)
        page = window._pages[key]
        self.wait(lambda: True)
        if isinstance(page, TreeTab):
            self.wait(lambda: page.table is not None and page.table.tree_model.rowCount() > 0)
            _present(page.table).tree_model.expand_all_children(0)
        elif isinstance(page, TreemapTab):
            self.wait(lambda: not page.widget.image.isNull())
        elif isinstance(page, FindTab):
            self.wait(lambda: page.model.rowCount() > 0)
        elif isinstance(page, DuplicatesTab):
            page.min_size.setText("1 MB")
            # Only the photo has real contents; the sparse files would match by size class.
            page.query.setText("ext:jpg")
            self.settle()
            page.find_duplicates()
            self.wait(lambda: bool(page._groups))
            page.results.expandAll()
        elif isinstance(page, CompareTab):
            page.use_current.setChecked(True)
            page.set_baseline(self.snapshot)
            page.compare()
            self.wait(lambda: page._job is None)
            if not page.model.rowCount():
                raise RuntimeError(f"no comparison: {page.message.text()}")
            page.model.set_expanded(0, True)
        for view in page.findChildren(QAbstractItemView):
            view.clearFocus()
        self.settle()

    def dialogs(self, theme: str) -> None:
        window, tree = self.window, _present(self.window._completed_tree)
        scan = ScanDialog(
            self.settings,
            window.runner,
            window,
            targets=[str(self.root)],
            volume_provider=lambda: VOLUMES,
        )
        node = _present(tree.find_path(self.root / "Downloads" / "linux-installer.iso"))
        for name, dialog in (("scan", scan), ("delete", DeleteDialog(tree, [node], parent=window))):
            dialog.show()
            self.wait(lambda: True)
            self.save(dialog, f"dialog-{name}", theme)
            dialog.reject()
            dialog.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def run(self) -> None:
        for theme in THEMES:
            apply_palette(self.app, theme)
            for key in TABS:
                self.prepare(key)
                self.save(self.window, f"tab-{key}", theme)
            self.window.show_tab("tree")
            self.dialogs(theme)
        self.window.close()
        self.wait(lambda: True)


def main() -> int:
    """Replace every screenshot in the output directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("docs/images"))
    parser.add_argument(
        "--root",
        type=Path,
        default=Path("/tmp/Home" if sys.platform != "win32" else "C:/Home"),  # noqa: S108 -- shown.
        help="New folder for the generated files. Its path is visible in the pictures.",
    )
    args = parser.parse_args()
    args.root.mkdir()
    try:
        args.out.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix="dafree-shots-", ignore_cleanup_errors=True) as profile:
            _Studio(args.root, args.out, Path(profile)).run()
    finally:
        # The folder did not exist before this run, so everything in it was generated.
        shutil.rmtree(args.root)  # noqa: TID251 -- generated by this run, see above.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

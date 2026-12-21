"""Lexical action protections that never resolve or follow filesystem links."""

from __future__ import annotations

import ntpath
import os
import posixpath
import sys
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path, PureWindowsPath

from dafree.paths import active_paths

type PathInput = str | os.PathLike[str]


class BlockReason(Enum):
    """A stable reason why a selected path cannot be acted on."""

    PROTECTED_PATH = "protected_path"
    VOLUME_ROOT = "volume_root"
    OUTSIDE_SCAN_ROOTS = "outside_scan_roots"
    ANCESTOR_SELECTED = "ancestor_selected"
    CHANGED_SINCE_SCAN = "changed_since_scan"
    MISSING = "missing"
    TRASH_UNAVAILABLE = "trash_unavailable"
    DESTINATION_EXISTS = "destination_exists"
    IS_MOUNT_POINT = "is_mount_point"
    INSIDE_MOUNT_POINT = "inside_mount_point"
    IS_SNAPSHOT = "is_snapshot"


def _normalise(path: PathInput, platform: str) -> str:
    value = os.fspath(path)
    if not value or "\0" in value:
        raise ValueError("action paths must be nonempty and contain no NUL")
    if platform == "win32":
        value = value.replace("/", "\\")
        if value.casefold().startswith("\\\\?\\unc\\"):
            value = "\\\\" + value[8:]
        elif value.startswith("\\\\?\\"):
            value = value[4:]
        if value.startswith("\\\\.\\") or value.startswith("\\\\?\\"):
            raise ValueError("device aliases are not supported for actions")
        normal = ntpath.normpath(value)
        drive, tail = ntpath.splitdrive(normal)
        # UNC roots have an empty tail rather than a slash tail.
        if not (drive and tail.startswith("\\")) and not (drive.startswith("\\\\") and not tail):
            raise ValueError("action paths must be absolute")
        return normal.casefold().rstrip("\\") + ("\\" if tail == "\\" else "")
    if not posixpath.isabs(value):
        raise ValueError("action paths must be absolute")
    normal = "/" + posixpath.normpath(value).lstrip("/")
    # Default macOS volumes can equate case and decomposed Unicode spellings.
    return unicodedata.normalize("NFD", normal).casefold() if platform == "darwin" else normal


def _within(path: str, root: str, platform: str) -> bool:
    separator = "\\" if platform == "win32" else "/"
    return path == root or path.startswith(root.rstrip(separator) + separator)


@dataclass(frozen=True)
class ProtectedPaths:
    """An immutable, component-aware policy over captured absolute path strings.

    Home and Applications protect the directory itself. System, application, and
    explicitly supplied extra paths protect their whole subtrees. Scan boundaries
    are bound when building a plan; no path is resolved against the filesystem.
    """

    _platform: str
    _exact: tuple[str, ...]
    _subtrees: tuple[str, ...]
    _volumes: tuple[str, ...] = ()
    _scan_roots: tuple[str, ...] | None = None

    @classmethod
    def system_default(
        cls,
        *,
        platform: str | None = None,
        home: PathInput | None = None,
        install_dir: PathInput | None = None,
        env: Mapping[str, str] | None = None,
    ) -> ProtectedPaths:
        """Build OS protections, with injectable paths/environment for isolated tests."""
        system = sys.platform if platform is None else platform
        environment = os.environ if env is None else env
        actual_home = Path.home() if home is None else home
        actual_install = (
            (
                Path(sys.executable).parent
                if getattr(sys, "frozen", False)
                else Path(__file__).parent.parent
            )
            if install_dir is None
            else install_dir
        )
        exact = [_normalise(actual_home, system)]
        if system == "win32":
            drive = environment.get("SystemDrive", "C:")
            defaults = {
                "WINDIR": f"{drive}\\Windows",
                "ProgramFiles": f"{drive}\\Program Files",
                "ProgramFiles(x86)": f"{drive}\\Program Files (x86)",
                "ProgramData": f"{drive}\\ProgramData",
            }
            protected = [environment.get(key) or default for key, default in defaults.items()]
        else:
            protected = ["/usr", "/bin", "/sbin", "/etc", "/boot"]
            if system == "darwin":
                protected.extend(("/System", "/Library"))
                exact.append(_normalise("/Applications", system))
        protected.append(os.fspath(actual_install))
        if (paths := active_paths()) is not None and paths.portable:
            protected.append(os.fspath(paths.data.parent))
        return cls(
            system,
            tuple(exact),
            tuple(_normalise(path, system) for path in protected),
        )

    def with_extra(self, paths: Iterable[PathInput]) -> ProtectedPaths:
        """Return a new policy protecting each extra path and everything below it."""
        return replace(
            self,
            _subtrees=tuple(
                dict.fromkeys(
                    (*self._subtrees, *(_normalise(path, self._platform) for path in paths))
                )
            ),
        )

    def with_scan_roots(
        self, roots: Iterable[PathInput], *, volumes: Iterable[PathInput] = ()
    ) -> ProtectedPaths:
        """Bind captured scan roots and volume mount roots without filesystem lookups."""
        return replace(
            self,
            _scan_roots=tuple(_normalise(path, self._platform) for path in roots),
            _volumes=tuple(
                dict.fromkeys(
                    (*self._volumes, *(_normalise(path, self._platform) for path in volumes))
                )
            ),
        )

    def check(self, p: PathInput) -> BlockReason | None:
        """Check one absolute path without stat, resolve, or symlink traversal."""
        value = _normalise(p, self._platform)
        if self._platform == "win32":
            anchor = str(PureWindowsPath(value).anchor).casefold().rstrip("\\")
            is_root = value.rstrip("\\") == anchor
        else:
            is_root = value == "/"
        if is_root or value in self._volumes:
            return BlockReason.VOLUME_ROOT
        if any(_within(root, value, self._platform) for root in (*self._exact, *self._subtrees)):
            # A recursive action on a parent would otherwise cover protected entries.
            return BlockReason.PROTECTED_PATH
        if any(_within(value, root, self._platform) for root in self._subtrees):
            return BlockReason.PROTECTED_PATH
        if self._platform != "win32" and value.split("/", 2)[1].startswith("lib"):
            return BlockReason.PROTECTED_PATH
        if self._scan_roots is not None and not any(
            _within(value, root, self._platform) for root in self._scan_roots
        ):
            return BlockReason.OUTSIDE_SCAN_ROOTS
        return None

    def _without_scan_roots(self) -> ProtectedPaths:
        return replace(self, _scan_roots=None)

    def _normalise(self, p: PathInput) -> str:
        return _normalise(p, self._platform)

    def _contains(self, path: PathInput, root: PathInput) -> bool:
        return _within(self._normalise(path), self._normalise(root), self._platform)

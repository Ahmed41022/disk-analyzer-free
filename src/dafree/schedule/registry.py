"""Coordinate validated schedule files with the user's native scheduler."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from dafree.paths import AppPaths
from dafree.schedule._locking import exclusive_lock, regular_entry
from dafree.schedule.runner import OsScheduler, scheduled_executable
from dafree.schedule.spec import (
    ScheduleSpec,
    load_schedule,
    save_schedule,
    schedule_path,
    validate_schedule_name,
)

_LOCK_TIMEOUT = 10.0


@dataclass(frozen=True)
class ScheduleEntry:
    """A configured schedule and its installed backend, if present."""

    spec: ScheduleSpec
    backend: str | None


def _registry_lock_path(directory: Path) -> Path:
    return directory / ".registry.lock"


def _config_identity(path: Path) -> os.stat_result | None:
    try:
        return regular_entry(path)
    except FileNotFoundError:
        return None


def add_schedule(
    spec: ScheduleSpec,
    paths: AppPaths,
    scheduler: OsScheduler,
    *,
    exe: Sequence[str] | None = None,
) -> None:
    """Publish a new validated config and install its task, rolling back on failure."""
    output = schedule_path(paths, spec.name)
    with exclusive_lock(_registry_lock_path(output.parent), timeout=_LOCK_TIMEOUT):
        if _config_identity(output) is not None:
            raise ValueError(f"schedule already exists: {spec.name}")
        if any(task.name == spec.name for task in scheduler.list()):
            raise ValueError(f"installed schedule already exists: {spec.name}; remove it first")
        # Stage with the existing validator and serializer. A hard link publishes
        # the complete file atomically without replacing a competing file.
        with tempfile.TemporaryDirectory(prefix=".registry-", dir=output.parent) as temporary:
            staged_paths = replace(paths, config=Path(temporary))
            save_schedule(spec, staged_paths)
            staged = schedule_path(staged_paths, spec.name)
            try:
                os.link(staged, output)
            except FileExistsError:
                raise ValueError(f"schedule already exists: {spec.name}") from None
            try:
                scheduler.install(spec, scheduled_executable() if exe is None else exe)
            except BaseException:
                # Never delete a file replaced by another writer.
                try:
                    if os.path.samestat(regular_entry(output), staged.stat()):
                        output.unlink()
                except (FileNotFoundError, ValueError):
                    pass
                raise


def list_schedules(paths: AppPaths, scheduler: OsScheduler) -> list[ScheduleEntry]:
    """List configured schedules, reporting invalid files and installed backends."""
    directory = paths.config / "schedules"
    # An empty registry still queries the scheduler so failures remain visible.
    if not directory.exists():
        scheduler.list()
        return []
    with exclusive_lock(_registry_lock_path(directory), timeout=_LOCK_TIMEOUT):
        installed = {task.name: task.backend for task in scheduler.list()}
        entries = []
        for path in sorted(directory.glob("*.toml")):
            try:
                if _config_identity(path) is None:
                    continue
                spec = load_schedule(paths, path.stem)
            except (ValueError, OSError) as error:
                raise ValueError(f"invalid schedule config {path}: {error}") from error
            entries.append(ScheduleEntry(spec, installed.get(spec.name)))
        return sorted(entries, key=lambda entry: entry.spec.name)


def remove_schedule(name: str, paths: AppPaths, scheduler: OsScheduler) -> None:
    """Remove the managed OS task first, then its config. Retry is safe on failure."""
    validate_schedule_name(name)
    output = schedule_path(paths, name)
    with exclusive_lock(_registry_lock_path(output.parent), timeout=_LOCK_TIMEOUT):
        original = _config_identity(output)
        if original is not None:
            load_schedule(paths, name)
        elif not any(task.name == name for task in scheduler.list()):
            raise ValueError(f"schedule not found: {name}")
        # Backends check ownership before modifying any OS entry. A missing
        # task is a no-op, allowing a retry after a config unlink failure.
        scheduler.remove(name)
        if original is not None:
            current = _config_identity(output)
            if current is None:
                return
            if not os.path.samestat(original, current):
                raise ValueError(f"schedule config changed during removal: {name}")
            output.unlink()

"""Coordinate validated schedule files with the user's native scheduler."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from dafree.paths import AppPaths
from dafree.schedule._locking import exclusive_lock, regular_entry
from dafree.schedule.runner import OsScheduler, SchedulerError, scheduled_executable, write_atomic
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
                scheduler.install(spec, scheduled_executable(paths) if exe is None else exe)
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


@dataclass
class _Change:
    name: str
    original: ScheduleEntry | None
    original_bytes: bytes | None
    current_identity: os.stat_result | None
    current_bytes: bytes | None
    file_changed: bool = False
    task_changed: bool = False


def _check_file(path: Path, change: _Change) -> None:
    identity = _config_identity(path)
    if identity is None and change.current_identity is None:
        return
    if (
        identity is None
        or change.current_identity is None
        or not os.path.samestat(identity, change.current_identity)
        or path.read_bytes() != change.current_bytes
    ):
        raise ValueError(f"schedule config changed during update: {change.name}")


def _restore_file(path: Path, change: _Change) -> None:
    _check_file(path, change)
    if change.original_bytes is None:
        path.unlink()
    elif change.current_identity is not None:
        write_atomic(path, change.original_bytes)
    else:
        # Publish without replacing a file created by an independent writer.
        with tempfile.TemporaryDirectory(prefix=".registry-", dir=path.parent) as temporary:
            staged = Path(temporary) / path.name
            write_atomic(staged, change.original_bytes)
            os.link(staged, path)


def _rollback(changes: list[_Change], paths: AppPaths, scheduler: OsScheduler) -> list[str]:
    errors: list[str] = []

    def restore_file(change: _Change) -> None:
        try:
            _restore_file(schedule_path(paths, change.name), change)
        except Exception as error:  # Continue restoring other entries.
            errors.append(f"{change.name} config: {error}")

    for change in reversed(changes):
        # A re-registered task may run immediately. Restore its original definition first.
        if change.file_changed and change.original_bytes is not None:
            restore_file(change)
        if change.task_changed:
            try:
                if change.original is not None and change.original.backend is not None:
                    scheduler.install(change.original.spec, scheduled_executable(paths))
                else:
                    scheduler.remove(change.name)
            except Exception as error:  # Continue restoring other entries.
                errors.append(f"{change.name} task: {error}")
        if change.file_changed and change.original_bytes is None:
            restore_file(change)
    return errors


def _apply_change(
    change: _Change,
    spec: ScheduleSpec | None,
    paths: AppPaths,
    staged_paths: AppPaths,
    scheduler: OsScheduler,
) -> None:
    path = schedule_path(paths, change.name)
    _check_file(path, change)
    if spec is None:
        if change.original is not None and change.original.backend is not None:
            scheduler.remove(change.name)
            change.task_changed = True
        _check_file(path, change)
        path.unlink()
        change.file_changed = True
        change.current_identity = None
        change.current_bytes = None
        return
    staged = schedule_path(staged_paths, change.name)
    if change.current_identity is None:
        os.link(staged, path)
    else:
        staged.replace(path)
    change.file_changed = True
    change.current_identity = regular_entry(path)
    change.current_bytes = path.read_bytes()
    scheduler.install(spec, scheduled_executable(paths))
    change.task_changed = True


def _prepare_changes(
    names: Sequence[str],
    before: dict[str, ScheduleEntry],
    paths: AppPaths,
    scheduler: OsScheduler,
) -> list[_Change]:
    installed = {task.name: task.backend for task in scheduler.list()}
    changes: list[_Change] = []
    for name in names:
        path = schedule_path(paths, name)
        identity = _config_identity(path)
        entry = before.get(name)
        if entry is None:
            if identity is not None or name in installed:
                raise ValueError(f"schedule changed since settings opened: {name}")
        elif (
            identity is None
            or load_schedule(paths, name) != entry.spec
            or installed.get(name) != entry.backend
        ):
            raise ValueError(f"schedule changed since settings opened: {name}")
        content = path.read_bytes() if identity is not None else None
        changes.append(_Change(name, entry, content, identity, content))
    return changes


def apply_schedule_changes(
    original: Sequence[ScheduleEntry],
    desired: Sequence[ScheduleSpec],
    paths: AppPaths,
    scheduler: OsScheduler,
    *,
    on_applied: Callable[[], None] | None = None,
) -> None:
    """Apply staged schedule edits and save settings, restoring changes on failure."""
    before = {entry.spec.name: entry for entry in original}
    after = {spec.name: spec for spec in desired}
    if len(before) != len(original) or len(after) != len(desired):
        raise ValueError("duplicate schedule name")
    names = sorted(
        name
        for name in before.keys() | after.keys()
        if name not in before or name not in after or before[name].spec != after[name]
    )
    if not names:
        if on_applied is not None:
            on_applied()
        return
    for name in names:
        validate_schedule_name(name)
    directory = paths.config / "schedules"
    with exclusive_lock(_registry_lock_path(directory), timeout=_LOCK_TIMEOUT):
        changes = _prepare_changes(names, before, paths, scheduler)

        # Validate and round-trip every new config before touching any native task.
        with tempfile.TemporaryDirectory(prefix=".registry-", dir=directory) as temporary:
            staged_paths = replace(paths, config=Path(temporary))
            for name in names:
                if name in after:
                    save_schedule(after[name], staged_paths)
                    if load_schedule(staged_paths, name) != after[name]:
                        raise ValueError(f"schedule did not round-trip: {name}")
            try:
                for change in changes:
                    _apply_change(change, after.get(change.name), paths, staged_paths, scheduler)
                if on_applied is not None:
                    on_applied()
            except BaseException as error:
                failures = _rollback(changes, paths, scheduler)
                if failures:
                    raise SchedulerError(
                        f"{error}; schedule rollback failed: {'; '.join(failures)}"
                    ) from error
                raise

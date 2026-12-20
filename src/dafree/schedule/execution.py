"""Execute a persisted schedule using the shared scan and report interfaces."""

from __future__ import annotations

import ntpath
import os
import re
import secrets
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from dafree import api
from dafree.paths import AppPaths, detect
from dafree.report.export import ExportOptions, write_export
from dafree.schedule._locking import exclusive_lock, regular_entry
from dafree.schedule.alerts import (
    AlertHit,
    FreeBelow,
    FreePctBelow,
    GrowthAbove,
    GrowthPctAbove,
    evaluate,
)
from dafree.schedule.notify import desktop_notification_context, notify
from dafree.schedule.spec import ScheduleSpec, load_schedule, schedule_path
from dafree.settings import ScanOptionsModel


@dataclass(frozen=True, slots=True)
class RunOutcome:
    """Published outputs and diagnostics from a completed scheduled scan."""

    snapshot: Path | None
    reports: tuple[Path, ...]
    alerts: tuple[AlertHit, ...]
    issues: int


def _request(spec: ScheduleSpec) -> api.ScanRequest:
    options: ScanOptionsModel = spec.scan
    return api.ScanRequest(
        tuple(Path(target).expanduser() for target in spec.targets),
        mode=options.mode,
        threads=options.threads,
        follow_symlinks=options.follow_symlinks,
        cross_filesystems=options.cross_filesystems,
        exclude=api.ExcludeRules(
            tuple(Path(path).expanduser() for path in options.exclude.paths),
            tuple(options.exclude.globs),
            options.exclude.hidden,
            options.exclude.system,
        ),
        owner=options.owner,
        hardlinks=options.hardlinks,
        include_ads=options.include_ads,
        show_ntfs_metafiles=options.show_ntfs_metafiles,
    )


def _matching_entry(path: Path, identity: os.stat_result) -> bool:
    try:
        return os.path.samestat(regular_entry(path), identity)
    except (OSError, ValueError):
        return False


def _managed_snapshots(directory: Path, name: str) -> list[tuple[Path, os.stat_result]]:
    # The timestamp starts immediately after the separator, so names containing
    # hyphens or double hyphens cannot claim another schedule's snapshots.
    pattern = re.compile(
        rf"dafree-{re.escape(name)}--[0-9]{{8}}T[0-9]{{12}}Z-[0-9a-f]{{16}}\.dafsnap"
    )
    candidates: list[tuple[int, int, str, Path, os.stat_result]] = []
    if not directory.exists():
        return []
    for path in directory.iterdir():
        if not pattern.fullmatch(path.name):
            continue
        try:
            identity = regular_entry(path)
            header = api.read_snapshot_header(path)
        except (OSError, ValueError, api.DafreeError):
            continue
        candidates.append((header.meta.finished_at, header.created_at, path.name, path, identity))
    return [(path, identity) for _, _, _, path, identity in sorted(candidates, reverse=True)]


def _baseline(snapshots: list[tuple[Path, os.stat_result]]) -> api.Tree | None:
    for path, identity in snapshots:
        if _matching_entry(path, identity):
            try:
                return api.load_snapshot(path)
            except (OSError, api.DafreeError):
                continue
    return None


def _save_and_rotate(
    tree: api.Tree,
    directory: Path,
    name: str,
    keep: int,
    snapshots: list[tuple[Path, os.stat_result]],
) -> Path | None:
    path = None
    if keep:
        directory.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        path = directory / f"dafree-{name}--{timestamp}-{secrets.token_hex(8)}.dafsnap"
        api.save_snapshot(tree, path, overwrite=False)
    # Reserve one slot for the new snapshot, even if the system clock moved backwards.
    for obsolete, identity in snapshots[max(0, keep - 1) :]:
        if _matching_entry(obsolete, identity):
            obsolete.unlink(missing_ok=True)
    return path


def _report_paths(spec: ScheduleSpec) -> tuple[Path, ...]:
    date = datetime.now().astimezone().date().isoformat()
    paths = tuple(
        Path(report.path_template.format(name=spec.name, date=date)).expanduser().absolute()
        for report in spec.reports
    )
    keys = {os.path.normcase(os.path.normpath(path)) for path in paths}
    if len(keys) != len(paths):
        raise ValueError("Scheduled reports require distinct output paths")
    for path in paths:
        if os.path.lexists(path):
            raise FileExistsError(f"Report already exists: {path}")
    return paths


def _windows_volume_path_key(path: str) -> str:
    key = ntpath.normcase(ntpath.normpath(path))
    verbatim = "\\\\?\\"
    verbatim_unc = verbatim + "unc\\"
    if key.startswith(verbatim_unc):
        key = "\\\\" + key.removeprefix(verbatim_unc)
    elif key.startswith(verbatim):
        dos_path = key.removeprefix(verbatim)
        if re.match(r"^[a-z]:\\", dos_path):
            key = dos_path
    if key.startswith("\\\\") and not key.startswith((verbatim, "\\\\.\\")):
        drive, remainder = ntpath.splitdrive(key)
        # commonpath treats a UNC share without a trailing slash as drive-relative.
        if not remainder and "\\" in drive.removeprefix("\\\\"):
            key += "\\"
    return key


def _common_volume(tree: api.Tree) -> api.VolumeInfo | None:
    meta = tree.meta()
    if not meta.volumes or meta.options.cross_filesystems:
        return None
    normalize = _windows_volume_path_key if os.name == "nt" else os.path.normpath
    common: api.VolumeInfo | None = None
    for target in meta.options.targets:
        absolute = normalize(os.fspath(target))
        matches: list[tuple[int, api.VolumeInfo]] = []
        for volume in meta.volumes:
            if not volume.mount or volume.total <= 0:
                continue
            mount = normalize(volume.mount)
            try:
                if os.path.commonpath((absolute, mount)) == mount:
                    matches.append((len(mount), volume))
            except ValueError:
                continue
        if not matches:
            return None
        volume = max(matches, key=lambda item: item[0])[1]
        if common is not None and common.mount != volume.mount:
            return None
        common = volume
    return common


def run_scheduled(
    name: str,
    *,
    paths: AppPaths | None = None,
    locale: str | None = None,
    notifier: Callable[[ScheduleSpec, Sequence[AlertHit], Sequence[Path]], None] | None = None,
) -> RunOutcome:
    """Run a schedule, publishing only a completed scan and never replacing reports.

    Recoverable filesystem issues are counted in the outcome. A cancelled scan
    raises InterruptedError before any outputs are written.
    """
    app_paths = paths if paths is not None else detect()
    config = schedule_path(app_paths, name)
    with exclusive_lock(config.with_name(f".run-{name}.lock")):
        regular_entry(config)
        spec = load_schedule(app_paths, name)
        reports = _report_paths(spec)
        result = api.scan(_request(spec))
        if result.summary.cancelled:
            raise InterruptedError("Scheduled scan cancelled")
        snapshot = None
        previous = None
        if spec.snapshot_dir is not None:
            directory = Path(spec.snapshot_dir).expanduser()
            snapshots = _managed_snapshots(directory, name)
            if any(isinstance(rule, (GrowthAbove, GrowthPctAbove)) for rule in spec.alerts):
                previous = _baseline(snapshots)
            snapshot = _save_and_rotate(
                result.tree, directory, name, spec.keep_snapshots, snapshots
            )
        with desktop_notification_context(spec):
            for path, report in zip(reports, spec.reports, strict=True):
                path.parent.mkdir(parents=True, exist_ok=True)
                write_export(path, result.tree, ExportOptions(report.format, locale=locale))
            volume = None
            if any(isinstance(rule, (FreeBelow, FreePctBelow)) for rule in spec.alerts):
                volume = _common_volume(result.tree)
            hits = evaluate(spec.alerts, result.tree, previous, volume)
            publish = notify if notifier is None else notifier
            publish(spec, hits, reports)
        return RunOutcome(snapshot, reports, tuple(hits), result.summary.issues.total)

"""Create, inspect, and run scheduled disk scans."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Literal, cast

import click

from dafree.cli.exit_codes import Exit
from dafree.cli.output import write_analysis
from dafree.i18n import _
from dafree.paths import AppPaths, detect
from dafree.report.pdf import ReportUnavailable
from dafree.schedule.alerts import PathAbove, format_alert, parse_alert
from dafree.schedule.cron import parse_cron
from dafree.schedule.execution import RunOutcome, run_scheduled
from dafree.schedule.registry import add_schedule, list_schedules, remove_schedule
from dafree.schedule.runner import SchedulerError, default_scheduler
from dafree.schedule.spec import ReportSpec, ScheduleSpec, validate_schedule_name
from dafree.settings import ScanOptionsModel

if TYPE_CHECKING:
    from dafree.cli.main import CliState


@click.group("schedule")
def schedule_command() -> None:
    """Create, inspect, or run scheduled disk scans."""


def _paths() -> AppPaths:
    try:
        return detect()
    except NotImplementedError as error:
        raise click.UsageError(str(error)) from error


def _absolute(value: str | Path) -> str:
    try:
        return str(Path(value).expanduser().absolute())
    except RuntimeError as error:
        raise ValueError(str(error)) from error


def _report(raw: str) -> ReportSpec:
    format_, separator, template = raw.partition(":")
    if not separator or format_ not in ("csv", "json", "html", "pdf") or not template:
        raise click.BadParameter(
            _("Use csv:PATH, json:PATH, html:PATH, or pdf:PATH."), param_hint="--report"
        )
    return ReportSpec(cast("Literal['csv', 'json', 'html', 'pdf']", format_), _absolute(template))


def _notification(raw: str) -> tuple[Literal["none", "desktop", "webhook", "both"], str | None]:
    mode, separator, url = raw.partition("=")
    match mode:
        case "none" | "desktop" if not separator:
            return mode, None
        case "webhook" | "both" if url:
            return mode, url
    raise click.BadParameter(
        _("Use none, desktop, webhook=URL, or both=URL."), param_hint="--notify"
    )


@schedule_command.command("add")
@click.option("--name", required=True)
@click.option("--cron", required=True, metavar="EXPRESSION")
@click.option("--target", "targets", multiple=True, required=True, type=click.Path(path_type=Path))
@click.option("--report", "reports", multiple=True, metavar="FORMAT:PATH")
@click.option("--snapshot-dir", type=click.Path(file_okay=False, path_type=Path))
@click.option("--keep", type=click.IntRange(0), default=10, show_default=True)
@click.option("--alert", "alerts", multiple=True, metavar="RULE")
@click.option("--notify", "notification", default="none", show_default=True)
@click.option("--elevated", is_flag=True)
@click.pass_obj
def schedule_add(  # noqa: PLR0913 -- Click supplies each schedule option by name.
    state: CliState,
    *,
    name: str,
    cron: str,
    targets: tuple[Path, ...],
    reports: tuple[str, ...],
    snapshot_dir: Path | None,
    keep: int,
    alerts: tuple[str, ...],
    notification: str,
    elevated: bool,
) -> None:
    """Save a named schedule and register it with the operating system."""
    try:
        validate_schedule_name(name)
        parse_cron(cron)
        mode, url = _notification(notification)
        rules = [parse_alert(alert) for alert in alerts]
        for index, rule in enumerate(rules):
            if isinstance(rule, PathAbove):
                rules[index] = PathAbove(_absolute(rule.path), rule.bytes)
        spec = ScheduleSpec(
            name,
            cron,
            [_absolute(path) for path in targets],
            scan=ScanOptionsModel(threads=state.threads),
            reports=[_report(report) for report in reports],
            snapshot_dir=_absolute(snapshot_dir) if snapshot_dir is not None else None,
            keep_snapshots=keep,
            alerts=rules,
            notify=mode,
            webhook_url=url,
            elevated=elevated,
        )
        add_schedule(spec, _paths(), default_scheduler())
    except ValueError as error:
        raise click.UsageError(str(error)) from error
    except (OSError, SchedulerError) as error:
        raise click.ClickException(str(error)) from error


@schedule_command.command("list")
@click.pass_obj
def schedule_list(state: CliState) -> None:
    """List saved schedules and their operating-system installation status."""
    try:
        entries = list_schedules(_paths(), default_scheduler())
    except (OSError, ValueError, SchedulerError) as error:
        raise click.ClickException(str(error)) from error
    columns = (
        ("name", _("Name")),
        ("cron", _("Cron")),
        ("installed", _("Installed")),
        ("backend", _("Scheduler")),
    )
    rows: list[dict[str, str | int | float | None]] = []
    for entry in entries:
        installed = entry.backend is not None
        label = (_("Yes") if installed else _("No")) if state.format == "table" else installed
        rows.append(
            {
                "name": entry.spec.name,
                "cron": entry.spec.cron,
                "installed": label,
                "backend": entry.backend if state.format != "table" else entry.backend or "—",
            }
        )
    write_analysis(state, columns, rows)


@schedule_command.command("remove")
@click.argument("name")
def schedule_remove(name: str) -> None:
    """Unregister a schedule and remove its saved definition."""
    try:
        validate_schedule_name(name)
        remove_schedule(name, _paths(), default_scheduler())
    except ValueError as error:
        raise click.UsageError(str(error)) from error
    except (OSError, SchedulerError) as error:
        raise click.ClickException(str(error)) from error


def _show_outcome(outcome: RunOutcome, state: CliState) -> None:
    alerts = [{"rule": format_alert(hit.rule), "value": hit.value} for hit in outcome.alerts]
    if state.format in {"json", "ndjson"}:
        click.echo(
            json.dumps(
                {
                    "snapshot": None if outcome.snapshot is None else str(outcome.snapshot),
                    "reports": list(map(str, outcome.reports)),
                    "alerts": alerts,
                    "issues": outcome.issues,
                },
                ensure_ascii=True,
                allow_nan=False,
            )
        )
        return
    if outcome.snapshot is not None:
        click.echo(_("Snapshot saved to {path}").format(path=outcome.snapshot))
    for path in outcome.reports:
        click.echo(_("Report written to {path}").format(path=path))
    for alert in alerts:
        click.echo(_("{rule}: {value}").format(**alert))
    if outcome.issues:
        click.echo(_("Scan completed with {count} issues.").format(count=outcome.issues))


@schedule_command.command("run")
@click.argument("name")
@click.pass_context
def schedule_run(ctx: click.Context, name: str) -> None:
    """Run a saved schedule immediately, independently of its OS registration."""
    state: CliState = ctx.obj
    try:
        validate_schedule_name(name)
    except ValueError as error:
        raise click.UsageError(str(error)) from error
    try:
        outcome = run_scheduled(name, paths=_paths(), locale=state.locale)
    except InterruptedError:
        ctx.exit(Exit.INTERRUPTED)
    except (OSError, ValueError, ReportUnavailable) as error:
        raise click.ClickException(str(error)) from error
    _show_outcome(outcome, state)
    if outcome.alerts:
        ctx.exit(Exit.ALERT)
    if outcome.issues:
        ctx.exit(Exit.PARTIAL)

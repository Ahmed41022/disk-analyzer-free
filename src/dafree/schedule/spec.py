"""Store a validated scheduled scan as TOML under the application config directory."""

from __future__ import annotations

import os
import re
import tempfile
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from string import Formatter
from typing import Literal
from urllib.parse import urlsplit

import tomli_w

from dafree.paths import AppPaths
from dafree.schedule.alerts import AlertRule, format_alert, parse_alert
from dafree.schedule.cron import parse_cron
from dafree.settings import ScanOptionsModel, decode_model, encode_model

_NAME = re.compile(r"[a-z0-9-]{1,40}")
_SURROGATE_KEY = "utf8_surrogate_hex"
_UINT32_MAX = (1 << 32) - 1
_REPORT_FIELDS = frozenset({"name", "date"})


@dataclass
class ReportSpec:
    """An output format and path template expanded for each scheduled run."""

    format: Literal["csv", "json", "html", "pdf"]
    path_template: str


@dataclass
class ScheduleSpec:
    """A named scan and its report, snapshot, alert, and notification options."""

    name: str
    cron: str
    targets: list[str]
    scan: ScanOptionsModel = field(default_factory=ScanOptionsModel)
    reports: list[ReportSpec] = field(default_factory=list)
    snapshot_dir: str | None = None
    keep_snapshots: int = 10
    alerts: list[AlertRule] = field(default_factory=list)
    notify: Literal["none", "desktop", "webhook", "both"] = "none"
    webhook_url: str | None = None
    elevated: bool = False


def validate_schedule_name(name: str) -> None:
    """Require the schedule name to be a safe cross-platform identifier."""
    if not _NAME.fullmatch(name):
        raise ValueError("schedule name must match [a-z0-9-]{1,40}")


def schedule_path(paths: AppPaths, name: str) -> Path:
    """Return the configured TOML path for a valid schedule name."""
    validate_schedule_name(name)
    return paths.config / "schedules" / f"{name}.toml"


def _path_text(value: str) -> None:
    if not value or "\x00" in value:
        raise ValueError("schedule paths must be nonempty and cannot contain NUL")


def validate_schedule(spec: ScheduleSpec) -> None:
    """Validate a schedule without reading or writing its configuration."""
    validate_schedule_name(spec.name)
    parse_cron(spec.cron)
    if not spec.targets:
        raise ValueError("schedule requires at least one target")
    for target in spec.targets:
        _path_text(target)
    if not 0 <= spec.scan.threads <= _UINT32_MAX:
        raise ValueError("scan.threads must fit in an unsigned 32-bit integer")
    if spec.snapshot_dir is not None:
        _path_text(spec.snapshot_dir)
    if spec.keep_snapshots < 0:
        raise ValueError("keep_snapshots must be nonnegative")
    for report in spec.reports:
        _path_text(report.path_template)
        for _, name, format_spec, conversion in Formatter().parse(report.path_template):
            if name is not None and (name not in _REPORT_FIELDS or format_spec or conversion):
                raise ValueError("report templates accept only {name} and {date} placeholders")
    if spec.notify in ("webhook", "both") and spec.webhook_url is None:
        raise ValueError("webhook notification requires a URL")
    if spec.webhook_url is not None:
        url = urlsplit(spec.webhook_url)
        if url.scheme not in ("http", "https") or not url.hostname:
            raise ValueError("webhook URL must use HTTP or HTTPS and contain a host")


def _encode_text(value: object) -> object:
    """Use a tagged UTF-8 surrogate-pass string only where TOML cannot store text."""
    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            return {_SURROGATE_KEY: value.encode("utf-8", "surrogatepass").hex()}
    elif isinstance(value, list):
        return [_encode_text(item) for item in value]
    elif isinstance(value, dict):
        return {key: _encode_text(item) for key, item in value.items()}
    return value


def _decode_text(value: object) -> object:
    if isinstance(value, list):
        return [_decode_text(item) for item in value]
    if isinstance(value, dict):
        if value.keys() == {_SURROGATE_KEY} and isinstance(raw := value[_SURROGATE_KEY], str):
            return bytes.fromhex(raw).decode("utf-8", "surrogatepass")
        return {key: _decode_text(item) for key, item in value.items()}
    return value


def _read_spec(data: dict[str, object]) -> ScheduleSpec:
    fields = data.copy()
    alert_text = decode_model(list[str], fields.pop("alerts", []), "schedule.alerts")
    try:
        spec = decode_model(ScheduleSpec, fields, "schedule")
    except TypeError as error:
        raise ValueError(f"incomplete schedule config: {error}") from error
    spec.alerts = [parse_alert(alert) for alert in alert_text]
    validate_schedule(spec)
    return spec


def load_schedule(paths: AppPaths, name: str) -> ScheduleSpec:
    """Read and validate one named schedule without creating or updating its file."""
    path = schedule_path(paths, name)
    with path.open("rb") as stream:
        data = _decode_text(tomllib.load(stream))
    if not isinstance(data, dict):
        raise ValueError("schedule must contain a TOML table")
    spec = _read_spec(data)
    if spec.name != name:
        raise ValueError("schedule name must match the filename")
    return spec


def save_schedule(spec: ScheduleSpec, paths: AppPaths) -> None:
    """Validate and atomically replace a schedule with a flushed sibling file."""
    data: dict[str, object] = encode_model(spec)
    data["alerts"] = [format_alert(rule) for rule in spec.alerts]
    validated = _read_spec(data)
    output = schedule_path(paths, validated.name)
    content = tomli_w.dumps(
        {key: _encode_text(value) for key, value in data.items() if value is not None}
    ).encode("utf-8")
    path: Path | None = None
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.NamedTemporaryFile(
            prefix=".schedule-", suffix=".tmp", dir=output.parent, delete=False
        ) as stream:
            path = Path(stream.name)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        path.replace(output)
        path = None
    finally:
        if path is not None:
            path.unlink(missing_ok=True)

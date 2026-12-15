"""Opt-in round-trip against the hosted test account's real scheduler."""

import os
import sys
from pathlib import Path
from uuid import uuid4

import pytest

from dafree.schedule.backends.crontab import CrontabScheduler
from dafree.schedule.backends.systemd import SystemdUserScheduler
from dafree.schedule.runner import SubprocessRunner, default_scheduler
from dafree.schedule.spec import ScheduleSpec

pytestmark = [
    pytest.mark.needs_scheduler,
    pytest.mark.skipif(
        os.environ.get("DAFREE_TEST_SCHEDULER") != "1",
        reason="requires a disposable test account with a scheduler",
    ),
]


def test_install_list_remove_roundtrip(tmp_path: Path) -> None:
    runner = SubprocessRunner()
    if sys.platform == "darwin":
        domain = f"gui/{os.getuid()}"
        probe = runner.run(["launchctl", "print", domain])
        assert probe.returncode == 0, (
            f"The macOS account has no GUI LaunchAgent domain {domain}: "
            f"{probe.stderr.strip() or probe.stdout.strip()}"
        )
    scheduler = default_scheduler(runner)
    if sys.platform.startswith("linux"):
        has_user_bus = SystemdUserScheduler(runner).available()
        assert isinstance(scheduler, SystemdUserScheduler if has_user_bus else CrontabScheduler)

    name = f"ci-{uuid4().hex[:16]}"
    spec = ScheduleSpec(name, "0 4 29 FEB *", [str(tmp_path)])
    command = [sys.executable, "-c", "pass"]
    try:
        scheduler.install(spec, command)
        assert name in {task.name for task in scheduler.list()}
        if isinstance(scheduler, SystemdUserScheduler):
            enabled = runner.run(["systemctl", "--user", "is-enabled", f"dafree-{name}.timer"])
            assert enabled.returncode == 0 and enabled.stdout.strip() == "enabled"
    finally:
        scheduler.remove(name)
    assert name not in {task.name for task in scheduler.list()}

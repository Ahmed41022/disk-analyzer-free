# Schedule configuration

Each schedule has a name, a five-field cron expression, and one or more scan
targets. Schedule specifications are stored under the application's
`schedules` configuration directory as `<name>.toml`. Names are one to 40
characters and use lowercase ASCII letters, digits, and hyphens.

```python
from dafree.paths import detect
from dafree.schedule.alerts import parse_alert
from dafree.schedule.spec import ReportSpec, ScheduleSpec, save_schedule

paths = detect()
save_schedule(
    ScheduleSpec(
        name="weekly-archive",
        cron="0 3 * * SUN",
        targets=["/data/archive"],
        reports=[ReportSpec("html", "/reports/{name}-{date}.html")],
        alerts=[parse_alert("total>500GB"), parse_alert("growth>10%")],
    ),
    paths,
)
```

Report paths support `{name}` and `{date}`. Scans can retain snapshots in a
chosen directory and use desktop or webhook notifications. Webhook
configuration requires an HTTP or HTTPS URL.

## Cron previews

The fields are minute, hour, day of month, month, and day of week. Use
wildcards, lists, inclusive ranges, and steps. Month and weekday names are
case-insensitive, and Sunday accepts either `0` or `7`. When both day fields
are restricted, a match in either field is sufficient. [Cronie crontab reference](https://man7.org/linux/man-pages/man5/crontab.5.html)

`parse_cron(...).next_runs(after, n)` returns up to `n` matching times after
`after`. When given a timezone-aware datetime, it skips daylight-saving gaps
and includes both occurrences of a repeated time.

## Alerts

| Expression | Compares |
| --- | --- |
| `total>500GB` | Scan size with a byte threshold |
| `free<20GB` | Free space with a byte threshold |
| `free<10%` | Free space as a percentage of capacity |
| `growth>500MB` | Scan growth in bytes |
| `growth>10%` | Scan growth as a percentage of the previous size |
| `path:/data/archive>100GB` | The recorded size of one path |

Thresholds are strict. Growth rules use the newest valid snapshot by scan
completion time. Percentage growth requires a nonzero previous size. Free
space rules require a volume with known capacity.

## Operating-system schedulers

- Windows registers tasks in the `DiskAnalyzerFree` folder under the current
  account. The task uses least privilege by default. Windows supports the
  elevated option and permits up to 48 triggers. [Microsoft Task Scheduler](https://learn.microsoft.com/en-us/windows/win32/taskschd/trigger-types)
- macOS registers a LaunchAgent in the current user's GUI session. The agent
  runs with that user's privileges. [Apple timed jobs](https://developer.apple.com/library/archive/documentation/MacOSX/Conceptual/BPSystemStartup/Chapters/ScheduledJobs.html)
- Linux uses a systemd user timer when a user manager is available and a tagged
  user crontab entry otherwise. A systemd timer can use up to 100 calendar
  entries. [systemd timer reference](https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html)

Registration validates the expression against the backend's calendar rules
before writing. Some combinations of a specific day-of-month and weekday
require a simpler expression on Windows or macOS.

## Notification delivery

Desktop alerts use the system tray on Windows and macOS and `notify-send` on
Linux. If desktop delivery is unavailable, the scheduler logs the failure.
Webhooks send one JSON POST containing the schedule name, host, alert values,
and output report paths. A delivery failure allows one retry.

The integration tests can exercise the real scheduler in a disposable test
account with `DAFREE_TEST_SCHEDULER=1`. Normal local test runs use fake command
runners.

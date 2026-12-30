# Reports and schedules

## Export a report

After a scan, choose **Menu → Export…**.

| Format | Use it for |
| --- | --- |
| [HTML](../reference/html-report.md) | A single page with charts and a treemap that opens in any browser, without an internet connection |
| [PDF](../reference/pdf-report.md) | Printing or archiving |
| [CSV](../reference/csv-export.md) | Spreadsheets. Tick **Excel-compatible CSV** for Excel |
| [JSON](../reference/json-export.md) | Scripts |

Reports contain file names and paths. Check them before you share a report. In a terminal, use [`dafree export`](../cli.md#export).

## Schedule scans

Choose **Menu → Scheduled scans…** and then **New schedule…**. A schedule can write reports, save snapshots and warn you, all without the app being open.

![Schedule editor with a weekly schedule and its next runs](../assets/scheduled-scan-editor.png)

The times use a cron expression, and the editor shows the next three runs:

| Expression | Runs |
| --- | --- |
| `0 9 * * *` | Every day at 09:00 |
| `0 3 * * SUN` | Every Sunday at 03:00 |
| `30 18 1 * *` | On the first day of each month at 18:30 |

## Alerts

| Alert | Warns when |
| --- | --- |
| `total>500GB` | The scanned folders are larger than 500 GB |
| `free<10%` | Less than 10% of the volume is free |
| `growth>10%` | The size grew by more than 10% since the last snapshot |

An alert can appear on the desktop, go to a webhook, or both. A webhook sends the schedule name, the computer's name, the alert values and the report paths to the address that you enter. This is the only time the app sends anything over the network.

See [Schedule configuration](../reference/schedules.md) for every option.

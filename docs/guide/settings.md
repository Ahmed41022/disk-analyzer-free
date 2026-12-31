# Settings

Open **Settings** from the toolbar. Nothing changes until you choose **OK**.

| Page | What you can change |
| --- | --- |
| General | Language, theme, units, row height, flat treemap colours and the [update check](updates.md) |
| Scanning defaults | Mode, links, hidden files, exclusions, owners and hard links |
| Duplicates defaults | Size limits, comparison method and hidden files |
| Shortcuts | A key for each action. See [Keyboard shortcuts](shortcuts.md) |
| Scheduled scans | See [Reports and schedules](reports.md#schedule-scans) |
| Advanced | NTFS system files, number of threads and the log folder |

A new language takes effect after a restart. Everything else applies at once.

## Settings file

The app and the `dafree` command share one file. `dafree config path` shows where it is.

| Key | Values | Default |
| --- | --- | --- |
| `theme` | `system`, `light`, `dark` | `system` |
| `locale` | `en_US`, `de`, `ar` or `null` for the system language | `null` |
| `units` | `auto`, `bytes`, `kilo`, `mega`, `giga`, `tera`, `peta`, `exa` | `auto` |
| `unit_style.system` | `traditional`, `iec`, `si` | `traditional` |
| `row_density` | `compact`, `comfortable` | `comfortable` |
| `default_scan.mode` | `auto`, `walk`, `mft` | `auto` |
| `default_scan.threads` | A number, or `0` for automatic | `0` |
| `default_scan.follow_symlinks` | `true`, `false` | `false` |
| `default_scan.cross_filesystems` | `true`, `false` | `false` |
| `default_scan.exclude.globs`, `.paths` | Lists of text | Empty |
| `default_scan.exclude.hidden`, `.system` | `true`, `false` | `false` |
| `default_scan.owner` | `off`, `lazy`, `eager` | `lazy` |
| `default_scan.hardlinks` | `dedup`, `count_all` | `dedup` |
| `dupes.min_size`, `dupes.max_size` | Bytes, or `null` for no maximum | `1048576`, `null` |
| `dupes.algo` | `blake3`, `xxh3_128`, `sha256` | `blake3` |
| `dupes.verify_bytes`, `dupes.include_hidden` | `true`, `false` | `false` |
| `treemap.flat_colours` | `true`, `false` | `true` |
| `check_for_updates` | `true`, `false` | `true` |

Read or change one with `dafree config get KEY` and `dafree config set KEY VALUE`. If the file is damaged, the app keeps a copy beside it and starts with the defaults.

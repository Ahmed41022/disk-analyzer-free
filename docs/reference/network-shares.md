# Network shares

Add a mapped drive or a UNC path such as `\\server\share\folder` on Windows.
On Linux and macOS, add the path where the share is mounted. Mounted network
volumes appear in the desktop volume picker. A volume stays visible when its
capacity is unavailable. [Windows drive type documentation](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getdrivetypew)

![New scan dialog showing a mapped drive and a UNC share with unavailable capacity](../assets/network-volumes.png)

Network scans use the file walker. The automatic worker count is 16 when a
scan target is on a detected network volume. An explicit thread count still
applies. Published allocation values for network entries carry the
`ALLOC_UNRELIABLE` flag. A directory read that fails with a network I/O error
is recorded as a scan issue, and other readable directories can still finish.

For Linux SMB/CIFS mounts, the scanner counts each file's logical size when
it cannot verify `serverino`. It reports `HARDLINK_DEDUP_DISABLED` in that case.
With `serverino`, the scanner matches hard links by file identity even when the
directory listing omits link counts.
[Linux CIFS mount options](https://man7.org/linux/man-pages/man8/mount.cifs.8.html#INODE_NUMBERS) · [Linux SMB directory handling](https://github.com/torvalds/linux/blob/v6.17/fs/smb/client/readdir.c#L192-L195)
The walker skips directory links when it cannot verify a stable identity.
Known filesystem types and Linux filesystem magic values support classification.
[Linux kernel filesystem magic values](https://github.com/torvalds/linux/blob/master/include/uapi/linux/magic.h)

Use `dafree scan --stats-json FILE PATH` or the Python
`ScanSummary.slowest_dirs` property to see up to ten network directory reads
ordered by duration. Values measure elapsed directory-read time in microseconds.
Local directory reads do not contribute to this list.

## Hosted integration test

The hosted Ubuntu test job starts a loopback SMB 3.1.1 server and mounts its test
share read-only. It exercises both `noserverino` and `serverino` using a
hard-linked fixture, and verifies that directory names are preserved in the CLI
timings. The fixture unmounts the share and removes its temporary server when
the test finishes.

| Ubuntu 24.04 package | Published version | License of fixture command | Purpose |
| --- | --- | --- | --- |
| [`samba`](https://packages.ubuntu.com/noble-updates/samba) | `2:4.19.5+dfsg-4ubuntu9.8` | [GPL-3.0-or-later](https://www.samba.org/samba/devel/copyright-policy.html) | Serve the SMB3 fixture with `smbd`. |
| [`cifs-utils`](https://packages.ubuntu.com/noble/cifs-utils) | `2:7.0-2ubuntu0.6` | [GPL-3.0-or-later](https://changelogs.ubuntu.com/changelogs/pool/main/c/cifs-utils/cifs-utils_7.0-2ubuntu0.6/copyright) | Mount the share through the Linux CIFS client with `mount.cifs`. |

These packages are used by the hosted test only. The workflow installs the
runner's available security updates and records the exact versions in the job
summary.

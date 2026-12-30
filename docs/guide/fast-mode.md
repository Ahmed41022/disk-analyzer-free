# Fast scans on Windows

NTFS keeps a table of every file on a volume. As an administrator, the app can read this table directly instead of opening each folder, which is usually much faster on large volumes.

## Use it

1. Open **New scan** and choose **Restart as administrator**.
2. Confirm the Windows prompt.
3. Leave **Mode** under **Options** on **Auto** and scan one or more whole NTFS volumes.

**Auto** uses the fast mode for a local NTFS volume or a folder directly below it, and a normal scan for everything else. In a scan of several drives, each drive uses the fastest mode it supports. If the fast mode cannot read a drive, the app says why and scans it normally. Choose **Fast scan** to insist on it, also for deeper folders.

In a terminal opened as administrator, run `dafree scan C:\ --mode mft`.

## Good to know

- The app only reads the volume. It needs administrator rights because Windows protects the table.
- The scan reads the table of the whole volume, even for a small folder. A normal scan can be faster there.
- Several folders of one volume use the fast mode only if all of them qualify, so that hard links between them count once.
- Following links and entering other volumes need the normal mode.

## Network drives

Network drives, ReFS and removable FAT or exFAT disks always use the normal scan. See [Network shares](../reference/network-shares.md).

# Fast scans on Windows

NTFS keeps a table of every file on a volume. As an administrator, the app can read this table directly instead of opening each folder, which is usually much faster on large volumes.

## Use it

1. Open **New scan** and choose **Restart as administrator**.
2. Confirm the Windows prompt.
3. Leave **Mode** on **Auto** and scan a whole NTFS volume.

**Auto** uses the fast mode for a local NTFS volume or a folder directly below it, and a normal scan for everything else. If the fast mode cannot start, the app says why and scans normally. Choose **MFT** to insist on it, also for deeper folders.

In a terminal opened as administrator, run `dafree scan C:\ --mode mft`.

## Good to know

- The app only reads the volume. It needs administrator rights because Windows protects the table.
- The scan reads the table of the whole volume, even for a small folder. A normal scan can be faster there.
- Following links and entering other volumes need the normal mode.

## Network drives

Network drives, ReFS and removable FAT or exFAT disks always use the normal scan. See [Network shares](../reference/network-shares.md).

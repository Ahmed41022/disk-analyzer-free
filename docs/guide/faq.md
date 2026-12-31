# Questions and problems

## Why does the total differ from Explorer or Finder?

- **Units.** By default 1 KB is 1,024 bytes, as in Windows Explorer. Finder uses 1,000, so its numbers look larger. Choose SI units in Settings to match it.
- **Unreadable folders.** Other programs may leave them out without a message. Here the **Issues** view lists them. Run the scan as an administrator to include them.
- **Hard links.** A file with several names counts once here and may count several times elsewhere. The Windows folder is a common example.
- **Hidden space.** Restore points, filesystem data and deleted files that are still open use space without appearing as files. The total of a scan is therefore smaller than the used space of the volume.
- **Cloud files.** Files that exist only online have a size but occupy almost nothing. Compare **Size** with **Allocated**. A scan lists OneDrive and similar folders without downloading any file.

## Is my data sent anywhere?

No. The app has no telemetry. When it starts, it reads the list of files of the latest release from GitHub to see whether a newer version exists. It sends nothing about you or your files, but GitHub sees your IP address, as with any website. You can [turn this off](updates.md#turn-the-check-off). A webhook that you set up yourself for a [scheduled scan](reports.md#alerts) also uses the network. The `dafree` command never looks for updates.

## A scan is slow

- Scan as administrator on Windows to use the [fast mode](fast-mode.md).
- Hard disks and network drives take much longer than SSDs. `dafree scan PATH --stats-json FILE` lists the slowest network folders.
- Exclude folders that you do not need, such as `**/node_modules/**`.
- A virus scanner may check every file that is opened, which affects the duplicate search most.

## I freed space but the volume is still full

Files in the Trash or Recycle Bin still use space until you empty it.

## An item is listed as blocked

The dialog shows the reason. **Changed since scan** means that the file is not the one you saw. Refresh the folder and try again. **Trash unavailable** means that the volume has no Trash. See [What protects you](deleting.md#what-protects-you).

## The Duplicates view is disabled

It needs a finished scan of files on this computer. Cancelled scans and opened snapshots do not have current file contents.

## The app does not start on Linux

The desktop app needs glibc 2.35 or newer and the X11 libraries, also on Wayland. See [Installing the desktop application](installers.md#linux). The `dafree` command works without a display.

## Report a problem

Choose **Settings → Advanced → Open log folder** and [open an issue](https://github.com/Ahmed41022/disk-analyzer-free/issues) with the relevant lines. Logs can contain file paths, so remove anything private first. Report security problems [privately](https://github.com/Ahmed41022/disk-analyzer-free/blob/main/SECURITY.md).

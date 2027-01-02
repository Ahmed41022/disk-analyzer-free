# Updates

When a newer version exists, the bar at the top shows **Update to** with its number. Choose it to see your options. You can also choose **Menu → Check for updates…** at any time.

## Install an update

| Installed with | What happens |
| --- | --- |
| Setup program for Windows (`-setup.exe`) | **Update now** downloads the new version, closes the app, installs the update and opens the app again |
| Any other package | **Open download page** leads to the new version. Install it [as before](installers.md) |

Your settings and snapshots stay. An open scan result closes with the app, so [save a snapshot](snapshots.md) first if you still need it. Nothing is downloaded or installed before you choose **Update now**.

## See what changed

After an update, the app shows once what changed since the version you had before. To open the list again, choose **Menu → What's new**. The list is in English and comes with the app, so it needs no connection. Python packages do not include it. See the [changelog](https://github.com/Ahmed41022/disk-analyzer-free/blob/main/CHANGELOG.md) instead.

## What the app checks

The app reads `SHA256SUMS.txt` of the [latest release](https://github.com/Ahmed41022/disk-analyzer-free/releases/latest) from GitHub over an encrypted connection. It starts a downloaded setup program only if the file matches the checksum in that list. The programs are not signed yet, so this protects against damaged downloads, but not against someone who takes over the project on GitHub.

If an update fails, the app stays at its version or can be installed again with the setup program from the download page. The file `update/setup.log` in the data folder of the app has the details.

## Turn the check off

Clear **Settings → General → Check for updates when the app starts**, or run `dafree config set check_for_updates false`. The app then uses the network for updates only when you choose **Check for updates…**.

Python packages do not check at the start. Update them with `pip install --upgrade`.

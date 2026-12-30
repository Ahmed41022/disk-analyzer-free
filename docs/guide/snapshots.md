# See what changed

Save a scan now and compare it with a later one to find out where your space went.

## Save a snapshot

After a scan, choose **File → Save snapshot…**. A `.dafsnap` file holds the names, sizes and dates from the scan, but no file contents. Anyone who can open the file can read your file names, so share it with care.

**File → Open snapshot…** opens a saved scan in its own view. You can browse and filter it, but not delete anything through it, because it describes the past.

## Compare

![Compare view with the growth of each folder since an earlier scan](../images/tab-compare-light.png#only-light)
![Compare view with the growth of each folder since an earlier scan](../images/tab-compare-dark.png#only-dark)

1. Open **Compare** and choose the older snapshot as the **Baseline**.
2. Tick **Use current scan**, or choose a second snapshot.
3. Choose **Compare**.

Expand a folder to see which part of it grew. Use **Status** and **Minimum size change** to hide small differences. A renamed or moved file appears as one removed and one added entry.

In a terminal, use [`dafree diff`](../cli.md#compare-scans). [Scheduled scans](reports.md#schedule-scans) can save snapshots for you.

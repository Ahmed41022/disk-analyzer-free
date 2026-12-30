# Your first scan

A scan reads the names and sizes of your files. It never opens or changes them.

1. Start **Disk Analyzer Free** and choose **New scan**.
2. Pick a volume and choose **Add selected volumes**, or choose **Add folder…**. You can add several.
3. Choose **Start scan**.

![New scan dialog with one folder added](../images/dialog-scan-light.png#only-light)
![New scan dialog with one folder added](../images/dialog-scan-dark.png#only-dark)

The largest folders appear while the scan is still running. **Pause** and **Cancel** act at once, and a cancelled scan keeps what it has found so far.

To scan from a terminal, run `dafree scan PATH`. See the [command line guide](../cli.md).

## Read the Tree view

![Tree view with folders sorted by size](../images/tab-tree-light.png#only-light)
![Tree view with folders sorted by size](../images/tab-tree-dark.png#only-dark)

| Column | Meaning |
| --- | --- |
| Size | The length of the files. A folder shows the total of everything inside it. |
| Parent share (%) | How much of its parent folder an item takes up. |
| Allocated | The space the files occupy on the disk. **≈** marks a value that the filesystem does not report reliably. |
| Files, Folders | How many are inside, at any depth. |
| Last modified | When the item last changed. |

**Size** and **Allocated** can differ a lot. Compressed and sparse files occupy less than their size, and many small files occupy more.

Click a column header to sort. Right-click a header to show the hidden **Owner** and **Extension** columns. Type in the search box above to filter the tree with the [query language](../reference/query-language.md), for example `size>1GB`.

## What is counted

- **Hard links** are several names for one file. The file counts once, so the total matches the space it uses.
- **Links and junctions** are listed but not followed.
- **Other volumes** mounted inside a folder are not entered.

You can change these rules in the **New scan** dialog. The **Issues** view lists folders that could not be read.

![Issues view without any problems](../images/tab-issues-light.png#only-light)
![Issues view without any problems](../images/tab-issues-dark.png#only-dark)

## Refresh a folder

Select a folder in the Tree view and press `F5` to read only that folder again. Its parents' totals update too. Run a full scan if files outside the folder share hard links with it.

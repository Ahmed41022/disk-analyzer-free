# Explore a scan

Every tab shows the same scan in a different way. **Up** and the path above a view set which folder it covers. Press `Ctrl+1` to `Ctrl+9` to switch between the first nine tabs.

## Treemap

Each rectangle is a file, and its area is the file's size. This is the quickest way to spot a few very large files.

![Treemap tab with one rectangle for each file](../images/tab-treemap-light.png#only-light)
![Treemap tab with one rectangle for each file](../images/tab-treemap-dark.png#only-dark)

Click a rectangle to select the file in the Tree tab. Double-click to zoom into its folder and use **Up** to go back. Move the pointer over a rectangle to see its name and size. **Settings → General** has an option for flat colours.

## Charts

![Charts tab with a pie chart and a bar chart](../images/tab-charts-light.png#only-light)
![Charts tab with a pie chart and a bar chart](../images/tab-charts-dark.png#only-dark)

Choose **Chart metric** to compare folders, extensions or categories by size, allocated space or number of files. The charts show the 15 largest groups and combine the rest as **Other**. Click a folder to open it.

## Top

![Top tab with the largest files](../images/tab-top-light.png#only-light)
![Top tab with the largest files](../images/tab-top-dark.png#only-dark)

Lists the 20 to 500 largest files or folders below the current folder. Tick **Leaf folders only** to skip folders whose size comes mostly from one subfolder.

## Types

![Types tab with sizes by file extension](../images/tab-types-light.png#only-light)
![Types tab with sizes by file extension](../images/tab-types-dark.png#only-dark)

Groups files by extension. Activate a row to list those files in the Find tab.

## Age

![Age tab with sizes and file counts by age](../images/tab-age-light.png#only-light)
![Age tab with sizes and file counts by age](../images/tab-age-dark.png#only-dark)

Shows how much space old files take. Edit **Age buckets** to choose the limits, such as `30d,1y,5y`. Many systems do not record when a file was last opened, so treat **Accessed** with care.

## Empty

![Empty tab with empty folders and zero-byte files](../images/tab-empty-light.png#only-light)
![Empty tab with empty folders and zero-byte files](../images/tab-empty-dark.png#only-dark)

Lists folders without any contents and files without any data. A folder that the scan could not read completely is never listed as empty.

## Find

![Find tab with files larger than one gigabyte](../images/tab-find-light.png#only-light)
![Find tab with files larger than one gigabyte](../images/tab-find-dark.png#only-dark)

Searches the scan with the [query language](../reference/query-language.md). Some examples:

| Query | Finds |
| --- | --- |
| `size>1GB` | Anything larger than 1 GB |
| `ext:iso,zip modified>1y` | Disk images and archives unchanged for a year |
| `type:dir files=0` | Folders without files |
| `report -path:**/Archive/**` | Names with "report" outside Archive folders |

The search box marks a mistake in the query with a red line. Point at it for an explanation.

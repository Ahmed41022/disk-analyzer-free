# Explore a scan

The button with three lines at the top right opens the menu with snapshots, export, scheduled scans and help. This guide calls it **Menu**. On macOS, these commands are in **File** and **Help** at the top of the screen.

The **Views** list on the left opens every view of a scan. The cards above it show the total size, the number of files and folders, and the largest folder. The arrow and the path above a view set which folder it covers. Press `Ctrl+1` to `Ctrl+9` to switch between the first nine views.

## Treemap

Each rectangle is a file, and its area is the file's size. This is the quickest way to spot a few very large files.

![Treemap view with one rectangle for each file](../images/tab-treemap-light.png#only-light)
![Treemap view with one rectangle for each file](../images/tab-treemap-dark.png#only-dark)

Click a rectangle to select the file in the Tree view. Double-click to zoom into its folder and use the arrow above the view to go back. Move the pointer over a rectangle to see its name and size. The largest files show their name and size. **Settings → General** has an option for shaded instead of flat colours.

## Charts

![Charts view with a pie chart and a bar chart](../images/tab-charts-light.png#only-light)
![Charts view with a pie chart and a bar chart](../images/tab-charts-dark.png#only-dark)

Choose **Chart metric** to compare folders, extensions or categories by size, allocated space or number of files. The charts show the 15 largest groups and combine the rest as **Other**. Click a folder to open it.

## Top

![Top view with the largest files](../images/tab-top-light.png#only-light)
![Top view with the largest files](../images/tab-top-dark.png#only-dark)

Lists the 20 to 500 largest files or folders below the current folder. Tick **Leaf folders only** to skip folders whose size comes mostly from one subfolder.

## Types

![Types view with sizes by file extension](../images/tab-types-light.png#only-light)
![Types view with sizes by file extension](../images/tab-types-dark.png#only-dark)

Groups files by extension. Activate a row to list those files in the Find view.

## Age

![Age view with sizes and file counts by age](../images/tab-age-light.png#only-light)
![Age view with sizes and file counts by age](../images/tab-age-dark.png#only-dark)

Shows how much space old files take. Edit **Age buckets** to choose the limits, such as `30d,1y,5y`. Many systems do not record when a file was last opened, so treat **Accessed** with care.

## Empty

![Empty view with empty folders and zero-byte files](../images/tab-empty-light.png#only-light)
![Empty view with empty folders and zero-byte files](../images/tab-empty-dark.png#only-dark)

Lists folders without any contents and files without any data. A folder that the scan could not read completely is never listed as empty.

## Find

![Find view with files larger than one gigabyte](../images/tab-find-light.png#only-light)
![Find view with files larger than one gigabyte](../images/tab-find-dark.png#only-dark)

Searches the scan with the [query language](../reference/query-language.md). Some examples:

| Query | Finds |
| --- | --- |
| `size>1GB` | Anything larger than 1 GB |
| `ext:iso,zip modified>1y` | Disk images and archives unchanged for a year |
| `type:dir files=0` | Folders without files |
| `report -path:**/Archive/**` | Names with "report" outside Archive folders |

The search box marks a mistake in the query with a red line. Point at it for an explanation.

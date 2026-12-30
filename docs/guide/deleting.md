# Delete and move files safely

Right-click an item in any result view, or press `Delete` for the selected rows. Nothing happens until you confirm the list of files.

![Delete dialog with one file and the Move to Trash option](../images/dialog-delete-light.png#only-light)
![Delete dialog with one file and the Move to Trash option](../images/dialog-delete-dark.png#only-dark)

## What protects you

- **Trash first.** Files go to the Trash or Recycle Bin unless you choose **Delete permanently**. That option needs an extra tick, and `Enter` never confirms it.
- **A fresh check.** The app looks at every item again right before acting. It skips anything that changed since the scan.
- **Links stay links.** Deleting a link removes only the link, never the files it points to.
- **Protected places.** Volume roots, your home folder itself, system folders and everything outside the scanned folders cannot be deleted.
- **Preview only, change nothing.** Runs every check and shows the result without changing anything.

Some network shares and removable disks have no Trash. The dialog then lists those items as blocked, and permanent deletion stays a separate choice. The same applies to items that are already in the Trash or Recycle Bin: delete them permanently, or empty the Trash, to free their space.

## Move files

**Move to…** asks for an existing folder. Files that already exist there are kept unless you tick **Replace files at destination**. Between two volumes, the app copies a file, verifies the copy and only then removes the original.

## Commands

`dafree delete` and `dafree mv` follow the same rules. Try them with `--dry-run` first. See [Delete and move files](../cli.md#delete-and-move-files).

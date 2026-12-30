# Remove duplicate files

The Duplicates view finds files with identical contents, whatever their names are.

![Duplicates view with one group of two identical photos](../images/tab-duplicates-light.png#only-light)
![Duplicates view with one group of two identical photos](../images/tab-duplicates-dark.png#only-dark)

1. Scan a folder, then open **Duplicates**.
2. Set the minimum size. Small files rarely save much space, and skipping them is faster.
3. Choose **Find duplicates**.
4. Choose a **keep rule**, such as **Keep oldest**, and select **Apply keep rule**. You can also tick files yourself.
5. Choose **Delete selected to Trash…** and review the list.

At least one copy in every group stays unticked by the keep rules. Before deleting, the app compares the files byte for byte and stops if a group would lose its last copy.

## How files are compared

The app first groups files by size, then compares the start and end of each candidate, and finally reads the remaining files completely. **BLAKE3** is a good default for the comparison. **Verify matching bytes** adds a direct comparison, which reads every match again.

Hard links are not duplicates, because removing one frees no space. Hidden files and folders inside the scanned folder are skipped unless you include them in **Settings → Duplicates defaults**.

In a terminal, use [`dafree dupes`](../cli.md#duplicates).

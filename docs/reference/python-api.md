# Python API

`dafree.api` is the supported Python interface. The other packages can change without notice.

```python
from dafree.api import ScanRequest, scan

result = scan(ScanRequest(["/data"]))
print(result.summary.files, result.summary.bytes)

tree = result.tree
for node in tree.children(tree.roots()[0]):
    print(tree.name(node), tree.node(node).size)
```

`scan` waits for the result. `start_scan` returns a handle with progress, pause and cancellation. Errors derive from `DafreeError`.

## Scanning

::: dafree.api.scan
    options:
      members: [scan, start_scan, ScanHandle, ScanResult]

::: dafree.api.ScanRequest

## Tree

::: dafree.api.tree.Tree

## Views and units

::: dafree.api
    options:
      members: [TreeView, ViewOptions, FilterSpec, SortKey, UnitMode, UnitSystem, UnitStyle, format_size, parse_size]

## Analysis

::: dafree.api.analysis

## Snapshots and comparison

::: dafree.api
    options:
      members: [save_snapshot, load_snapshot, read_snapshot_header, compare_trees]

## Errors

::: dafree.api.errors

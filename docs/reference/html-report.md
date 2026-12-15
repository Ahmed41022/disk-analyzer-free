# HTML report

`dafree.report.html.write_html(path, tree, scope, opts)` creates a new UTF-8
file with scan totals and ranked tables of folders and files. It can also include
extension and modification-age charts and a static treemap. Open the file in a
browser or print it. The charts, treemap, and stylesheet are embedded in the file.

```python
from pathlib import Path

from dafree.api import ScanRequest, scan
from dafree.report.html import HtmlOptions, write_html

tree = scan(ScanRequest(["."])).tree
write_html(Path("report.html"), tree, 0, HtmlOptions(top_n=20, depth=2, locale="en_US"))
```

Use scope `0` for all scan targets or pass the node ID of a folder to report that
subtree. `top_n` limits each ranking. `depth` controls treemap expansion relative
to the scope, up to the native limit of 255 levels and 2,000 rectangles.
`include_charts=False` hides the extension and age charts and the bars in the
folder table. `include_treemap=False` hides the treemap independently. Set
`include_files=False` to omit the largest-files table and individual file
rectangles in the treemap. Totals and chart aggregates still use the full scope.

Reports support English, Arabic, and German and use the current application
language by default. Arabic reports use right-to-left layout. Age buckets use the
scan completion time, so reopening a saved scan gives the same age breakdown.

# PDF report

Install the GUI extra with `pip install 'disk-analyzer-free[gui]'`.
`dafree.report.pdf.write_pdf(path, tree, scope, opts)` creates a new PDF
with scan totals, ranked folders and files, and optional extension and
modification-age charts. The report is self-contained and text is selectable.
The writer can run with an existing desktop application or create an offscreen
Qt application from the main thread in a standalone process.

```python
from pathlib import Path

from dafree.api import ScanRequest, scan
from dafree.report.pdf import PdfOptions, write_pdf

tree = scan(ScanRequest(["."])).tree
write_pdf(Path("report.pdf"), tree, 0, PdfOptions(paper="A4", locale="en_US"))
```

Pass scope `0` for all scan targets or a folder's node ID for its subtree.
`paper` accepts `"A4"` and `"Letter"`, and `top_n` limits each ranking.
Set `include_charts=False` to omit the chart pages and `include_files=False` to
omit the largest-files table. Reports use the active
language by default and also accept an explicit English, Arabic, or German
locale. Arabic uses right-to-left layout. For automated extraction with pypdf,
use `page.extract_text(extraction_mode="layout")` to extract ranked Arabic names in word
order. The extractor can split headings or reorder mixed-direction paths.
The writer raises `FileExistsError` if the destination exists.

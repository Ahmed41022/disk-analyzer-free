"""Compare Qt and PDF extraction with available system fonts."""

import json
from io import BytesIO
from pathlib import Path
from runpy import run_path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, QSizeF
from PySide6.QtGui import QFont, QFontDatabase, QFontInfo, QPainter, QPdfWriter
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QTextDocument
from pypdf import PdfReader

canonicalize_arabic_text = run_path("src/dafree/report/_pdf_text.py")["canonicalize_arabic_text"]

app = QApplication([])
arabic = QFontDatabase.families(QFontDatabase.WritingSystem.Arabic)
families = list(dict.fromkeys(["Geeza Pro", "Arial", "Tahoma", "Arial Unicode MS", *arabic]))
print(json.dumps({"arabic_system_families": arabic}, ensure_ascii=True))
output = Path("build/pdf-font-probe")
output.mkdir(parents=True, exist_ok=True)

for index, family in enumerate(families):
    data = QByteArray()
    buffer = QBuffer(data)
    if not buffer.open(QIODevice.OpenModeFlag.WriteOnly):
        raise OSError("Could not open memory buffer")
    writer = QPdfWriter(buffer)
    writer.setResolution(96)
    font = QFont(family, 10)
    for tag in ("liga", "clig"):
        font.setFeature(QFont.Tag(tag), 0)
    doc = QTextDocument()
    doc.setDefaultFont(font)
    doc.setPageSize(QSizeF(690, 900))
    doc.setHtml(
        '<h1 dir="rtl">تقرير استخدام القرص</h1>'
        '<div dir="rtl"><b>مجلد البيانات</b></div>'
        '<div dir="rtl">في بداية الأسبوع</div>'
        '<div dir="rtl">اختبار مساحة الملفات</div>'
        '<div dir="ltr"><b>file0.bin</b></div>'
        '<div dir="ltr">office.archive.zip</div>'
    )
    painter = QPainter(writer)
    doc.drawContents(painter, QRectF(0, 0, 690, 900))
    painter.end()
    buffer.close()
    raw = canonicalize_arabic_text(memoryview(data.data()).tobytes())
    (output / f"{index:02}.pdf").write_bytes(raw)
    page = PdfReader(BytesIO(raw)).pages[0]
    layout = page.extract_text(extraction_mode="layout")
    plain = page.extract_text()
    print(json.dumps({
        "index": index,
        "family": family,
        "matched": QFontInfo(font).family(),
        "fonts": [f.get_object()["/BaseFont"] for f in page["/Resources"]["/Font"].values()],
        "arabic": [label in layout for label in ("مجلد البيانات", "في بداية الأسبوع", "مساحة الملفات")],
        "latin": ["file0.bin" in plain, "file0.bin" in layout, "office.archive.zip" in plain],
        "layout": " ".join(layout.split()),
    }, ensure_ascii=True))

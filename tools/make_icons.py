"""Generate the Windows and macOS application icons from the scalable drawing."""

import argparse
import os
import struct
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QIODevice, QRectF
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src/dafree/gui/theme/app.svg"
WINDOWS = ROOT / "packaging/windows/dafree.ico"
MACOS = ROOT / "packaging/macos/dafree.icns"
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
# Icon types that hold PNG data, with their size in pixels.
ICNS_TYPES = (
    (b"icp4", 16),
    (b"icp5", 32),
    (b"ic11", 32),
    (b"ic12", 64),
    (b"ic07", 128),
    (b"ic13", 256),
    (b"ic08", 256),
    (b"ic14", 512),
    (b"ic09", 512),
    (b"ic10", 1024),
)
# Apple's icon grid leaves more space around the shape than the drawing does.
MACOS_SCALE = 0.89
_WHOLE_BYTE = 256


def render(renderer: QSvgRenderer, size: int, scale: float = 1.0) -> bytes:
    """Draw the icon at one size and return it as PNG data."""
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(0)
    margin = size * (1 - scale) / 2
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(margin, margin, size - 2 * margin, size - 2 * margin))
    painter.end()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "PNG"):  # type: ignore[call-overload]
        raise OSError("could not encode the icon")
    return bytes(buffer.data().data())


def ico(images: dict[int, bytes]) -> bytes:
    """Pack PNG images into a Windows icon."""
    offset = 6 + 16 * len(images)
    header, body = struct.pack("<HHH", 0, 1, len(images)), b""
    for size, data in images.items():
        edge = size % _WHOLE_BYTE  # A stored zero means 256 pixels.
        header += struct.pack("<BBBBHHII", edge, edge, 0, 0, 1, 32, len(data), offset + len(body))
        body += data
    return header + body


def icns(images: list[tuple[bytes, bytes]]) -> bytes:
    """Pack PNG images into a macOS icon."""
    body = b"".join(kind + struct.pack(">I", 8 + len(data)) + data for kind, data in images)
    return b"icns" + struct.pack(">I", 8 + len(body)) + body


def main() -> int:
    """Write both icon files."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    _app = QGuiApplication([])
    renderer = QSvgRenderer(str(SOURCE))
    if not renderer.isValid():
        raise ValueError(f"cannot read {SOURCE}")
    WINDOWS.write_bytes(ico({size: render(renderer, size) for size in ICO_SIZES}))
    MACOS.write_bytes(
        icns([(kind, render(renderer, size, MACOS_SCALE)) for kind, size in ICNS_TYPES])
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

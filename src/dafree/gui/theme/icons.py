"""Line icons drawn in the colours of the active palette."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer

_SCALES = (1, 2, 3)
# Strokes on a 24 by 24 grid.
_LINES = {
    "add": "M12 5v14M5 12h14",
    "pause": "M9 5v14M15 5v14",
    "resume": "M8 5l11 7-11 7z",
    "cancel": "M6 6l12 12M18 6L6 18",
    "refresh": "M20 11a8 8 0 1 0-2 6M20 5v6h-6",
    "settings": (
        "M10.3 5.2L10.5 2.7L13.5 2.7L13.7 5.2L15.6 6.0L17.5 4.4L19.6 6.5L18.0 8.4L18.8 10.3"
        "L21.3 10.5L21.3 13.5L18.8 13.7L18.0 15.6L19.6 17.5L17.5 19.6L15.6 18.0L13.7 18.8"
        "L13.5 21.3L10.5 21.3L10.3 18.8L8.4 18.0L6.5 19.6L4.4 17.5L6.0 15.6L5.2 13.7L2.7 13.5"
        "L2.7 10.5L5.2 10.3L6.0 8.4L4.4 6.5L6.5 4.4L8.4 6.0z"
        "M12 9a3 3 0 1 0 .1 0"
    ),
    "menu": "M4 7h16M4 12h16M4 17h16",
    "search": "M11 4a7 7 0 1 0 .1 0M16 16l5 5",
    "up": "M12 19V5M6 11l6-6 6 6",
    "drive": (
        "M5 6h14a3 3 0 0 1 3 3v6a3 3 0 0 1-3 3H5a3 3 0 0 1-3-3V9a3 3 0 0 1 3-3zM6 14h5M17 14h.5"
    ),
    "network": "M5 4h14v10H5zM12 14v4M5 20h14M12 18v2",
    "tree": "M5 5h6M5 12h9M5 19h12M5 5v14",
    "treemap": "M4 4h9v16H4zM13 4h7v8h-7zM13 12h7v8h-7z",
    "charts": "M12 3a9 9 0 1 0 9 9h-9z",
    "top": "M5 20V10M12 20V4M19 20v-7",
    "types": "M7 3h7l4 4v14H7zM14 3v4h4",
    "age": "M12 3a9 9 0 1 0 .1 0M12 7v5l3 2",
    "find": "M11 4a7 7 0 1 0 .1 0M16 16l5 5",
    "duplicates": "M8 8h12v12H8zM4 16V4h12",
    "empty": "M3 6h6l2 2h10v11H3z",
    "compare": "M8 4v16M16 4v16M4 8l4-4 4 4M12 16l4 4 4-4",
    "issues": "M12 4l9 16H3zM12 10v4M12 17v.5",
    "snapshot": "M4 8h4l2-3h4l2 3h4v11H4zM12 10a3.500 3.500 0 1 0 .1 0",
}


def render_svg(body: str, size: int, scale: int = 1) -> QPixmap:
    """Draw SVG shapes from the 24 by 24 grid for one device pixel ratio."""
    pixmap = QPixmap(size * scale, size * scale)
    pixmap.fill(Qt.GlobalColor.transparent)
    source = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{body}</svg>'
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(source.encode())).render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(scale)
    return pixmap


def svg_icon(body: str, size: int) -> QIcon:
    """Build an icon that stays sharp on scaled displays."""
    icon = QIcon()
    for scale in _SCALES:
        icon.addPixmap(render_svg(body, size, scale))
    return icon


def _stroke(name: str, colour: str) -> str:
    return (
        f'<path d="{_LINES[name]}" fill="none" stroke="{colour}" stroke-width="1.8" '
        'stroke-linecap="round" stroke-linejoin="round"/>'
    )


def line_icon(
    name: str,
    palette: QPalette,
    *,
    size: int = 18,
    role: QPalette.ColorRole = QPalette.ColorRole.WindowText,
    checked: str | None = None,
) -> QIcon:
    """Draw one line icon, with variants for disabled, selected and checked controls."""
    icon = QIcon()
    disabled = palette.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText)
    colours = (
        (QIcon.Mode.Normal, palette.color(role)),
        (QIcon.Mode.Disabled, disabled),
        (QIcon.Mode.Selected, palette.color(QPalette.ColorRole.HighlightedText)),
    )
    states = [(QIcon.State.Off, name)]
    if checked is not None:
        states.append((QIcon.State.On, checked))
    for mode, colour in colours:
        for state, drawing in states:
            for scale in _SCALES:
                icon.addPixmap(
                    render_svg(_stroke(drawing, colour.name()), size, scale), mode, state
                )
    return icon


def has_line_icon(name: str) -> bool:
    """Return whether a drawing exists for a view or command."""
    return name in _LINES

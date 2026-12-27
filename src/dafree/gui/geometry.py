"""Window sizes that stay usable on small or highly scaled screens."""

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QWidget

# Leave room for the title bar and window borders, which Qt does not include in resize().
_FRAME = QSize(20, 40)


def resize_to_screen(window: QWidget, width: int, height: int) -> None:
    """Use the preferred size unless the window's screen has less space available."""
    parent = window.parentWidget()
    screen = (parent if parent is not None else window).screen()
    window.resize(QSize(width, height).boundedTo(screen.availableGeometry().size() - _FRAME))

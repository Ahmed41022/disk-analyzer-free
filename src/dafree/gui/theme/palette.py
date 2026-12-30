"""Fusion palettes and live system-theme tracking."""

import re
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Literal

from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

Theme = Literal["system", "light", "dark"]


@dataclass(frozen=True, slots=True)
class ThemeColours:
    """The colours of one theme. Tests check their contrast against WCAG 2.2."""

    window: str
    base: str
    alternate: str
    button: str
    text: str
    muted: str
    disabled: str
    accent: str
    on_accent: str
    highlight: str
    on_highlight: str
    link: str
    line: str
    outline: str


DARK = ThemeColours(
    window="#12131c",
    base="#1b1d2a",
    alternate="#1f2130",
    button="#262939",
    text="#eceefa",
    muted="#a3a9c6",
    disabled="#6b7090",
    accent="#8f86ff",
    on_accent="#0f0d2b",
    highlight="#3b377a",
    on_highlight="#ffffff",
    link="#aaa4ff",
    line="#2f3249",
    outline="#7d83a6",
)
LIGHT = ThemeColours(
    window="#f4f5fb",
    base="#ffffff",
    alternate="#f8f8fd",
    button="#ffffff",
    text="#1a1c2c",
    muted="#5c6180",
    disabled="#9297b0",
    accent="#5b4ee6",
    on_accent="#ffffff",
    highlight="#dedbff",
    on_highlight="#1e1a4d",
    link="#4a3fd0",
    line="#dcdeee",
    outline="#777c9c",
)


def on_accent_colour(palette: QPalette) -> QColor:
    """Pick the text colour for accent backgrounds of the theme that owns this palette."""
    accent = palette.color(QPalette.ColorRole.Accent).name()
    return QColor(DARK.on_accent if accent == DARK.accent else LIGHT.on_accent)


def _palette(colours: ThemeColours) -> QPalette:
    palette, role = QPalette(), QPalette.ColorRole
    for target, colour in (
        (role.Window, colours.window),
        (role.WindowText, colours.text),
        (role.Base, colours.base),
        (role.AlternateBase, colours.alternate),
        (role.Text, colours.text),
        (role.Button, colours.button),
        (role.ButtonText, colours.text),
        (role.Accent, colours.accent),
        (role.Highlight, colours.highlight),
        (role.HighlightedText, colours.on_highlight),
        (role.ToolTipBase, colours.button),
        (role.ToolTipText, colours.text),
        (role.PlaceholderText, colours.muted),
        (role.Link, colours.link),
    ):
        palette.setColor(target, QColor(colour))
    for target in (role.Text, role.ButtonText, role.WindowText):
        palette.setColor(QPalette.ColorGroup.Disabled, target, QColor(colours.disabled))
    return palette


def _stylesheet(colours: ThemeColours, name: str) -> str:
    """Fill the packaged sheet with one theme's colours and pictures.

    The colours differ between the themes, so Qt also applies the sheet to open widgets again.
    """
    folder = Path(__file__).parent
    text = (folder / "style.qss").read_text(encoding="utf-8")
    values = {field.name: getattr(colours, field.name) for field in fields(colours)}
    values["arrow"] = (folder / f"chevron-{name}.svg").as_posix()
    values["arrow_up"] = (folder / f"chevron-up-{name}.svg").as_posix()
    values["arrow_on_accent"] = (folder / f"chevron-accent-{name}.svg").as_posix()
    values["check"] = (folder / f"check-{name}.svg").as_posix()
    return re.sub(r"@([a-z_]+)@", lambda match: values[match[1]], text)


def _set_palette(app: QApplication, dark: bool) -> None:
    """Apply a light or dark palette and the packaged stylesheet only when needed."""
    colours = DARK if dark else LIGHT
    palette, stylesheet = _palette(colours), _stylesheet(colours, "dark" if dark else "light")
    if app.palette() != palette:
        app.setPalette(palette)
    # Clearing the sheet first would delete a style that is still in use.
    if app.styleSheet() != stylesheet:
        app.setStyleSheet(stylesheet)


def apply_palette(app: QApplication, theme: Theme) -> None:
    """Apply the selected palette and packaged, palette-based stylesheet."""
    dark = theme == "dark" or (
        theme == "system" and app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    )
    _set_palette(app, dark)


class ThemeController(QObject):
    """Apply committed theme choices and follow system color-scheme changes."""

    def __init__(
        self,
        app: QApplication,
        theme: Theme,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._app = app
        self._theme = theme
        self._scheme = app.styleHints().colorScheme()
        self._closed = False
        app.styleHints().colorSchemeChanged.connect(self._scheme_changed)

    def set_theme(self, theme: Theme) -> None:
        """Commit a theme selection and immediately apply its effective palette."""
        if self._closed:
            return
        self._theme = theme
        self._apply()

    def _scheme_changed(self, scheme: Qt.ColorScheme) -> None:
        if self._closed:
            return
        self._scheme = scheme
        if self._theme == "system":
            self._apply()

    def _apply(self) -> None:
        dark = self._theme == "dark" or (
            self._theme == "system" and self._scheme == Qt.ColorScheme.Dark
        )
        _set_palette(self._app, dark)

    def close(self) -> None:
        """Stop observing system theme changes; repeated calls are safe."""
        if self._closed:
            return
        self._closed = True
        self._app.styleHints().colorSchemeChanged.disconnect(self._scheme_changed)

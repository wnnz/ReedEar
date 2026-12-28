"""Live theme manager synchronizing QFluentWidgets, QApplication palette, canvas, and waveform."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication
from qfluentwidgets import Theme, isDarkTheme, setTheme, setThemeColor

from reedear.config import ThemeChoice
from reedear.ui.theme.tokens import (
    DARK_CANVAS_PALETTE,
    LIGHT_CANVAS_PALETTE,
    PRINT_PALETTE,
    CanvasPalette,
)


def _build_qt_palette(tokens: CanvasPalette) -> QPalette:
    """Build a QPalette matching CanvasPalette so OS dark/light mode never bleeds into pages."""
    pal = QPalette()
    surface = QColor(tokens.surface_bg)
    paper = QColor(tokens.paper_bg)
    ink = QColor(tokens.primary_ink)
    muted = QColor(tokens.secondary_ink)
    accent = QColor(tokens.accent)

    pal.setColor(QPalette.ColorRole.Window, surface)
    pal.setColor(QPalette.ColorRole.WindowText, ink)
    pal.setColor(QPalette.ColorRole.Base, paper)
    pal.setColor(QPalette.ColorRole.AlternateBase, surface)
    pal.setColor(QPalette.ColorRole.Text, ink)
    pal.setColor(QPalette.ColorRole.Button, paper)
    pal.setColor(QPalette.ColorRole.ButtonText, ink)
    pal.setColor(QPalette.ColorRole.ToolTipBase, paper)
    pal.setColor(QPalette.ColorRole.ToolTipText, ink)
    pal.setColor(QPalette.ColorRole.PlaceholderText, muted)
    pal.setColor(QPalette.ColorRole.Highlight, accent)
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    return pal


class ThemeManager(QObject):
    """Central theme controller emitting live palette updates across custom canvases."""

    theme_changed = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self._mode: ThemeChoice = "light"

    @property
    def mode(self) -> ThemeChoice:
        return self._mode

    @property
    def is_dark(self) -> bool:
        return bool(isDarkTheme())

    @property
    def palette(self) -> CanvasPalette:
        return DARK_CANVAS_PALETTE if self.is_dark else LIGHT_CANVAS_PALETTE

    @property
    def print_palette(self) -> CanvasPalette:
        return PRINT_PALETTE

    def apply_theme(self, mode: ThemeChoice, accent_hex: str = "#2563EB") -> None:
        self._mode = mode
        mapping = {
            "light": Theme.LIGHT,
            "dark": Theme.DARK,
            "auto": Theme.AUTO,
        }
        setTheme(mapping.get(mode, Theme.LIGHT))
        if accent_hex:
            setThemeColor(QColor(accent_hex))
        active_tokens = self.palette
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setPalette(_build_qt_palette(active_tokens))
        self.theme_changed.emit(active_tokens)


theme_manager = ThemeManager()

"""Live theme manager synchronizing QFluentWidgets, score canvas, and waveform."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QColor
from qfluentwidgets import Theme, isDarkTheme, setTheme, setThemeColor

from reedear.config import ThemeChoice
from reedear.ui.theme.tokens import (
    DARK_CANVAS_PALETTE,
    LIGHT_CANVAS_PALETTE,
    PRINT_PALETTE,
    CanvasPalette,
)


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
        self.theme_changed.emit(self.palette)


theme_manager = ThemeManager()

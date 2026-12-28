"""Unified App* feedback helpers (InfoBar toasts, progress bar, and localized file dialogs)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QWidget
from qfluentwidgets import InfoBar, InfoBarPosition, ProgressBar

from reedear.i18n import i18n


class AppProgressBar(ProgressBar):
    """Fluent linear progress bar."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent=parent)
        self.setRange(0, 100)
        self.setValue(0)


class AppToast:
    """Centralized non-blocking Fluent InfoBar notifications."""

    @staticmethod
    def success(parent: QWidget, message: str, duration_ms: int = 3200) -> None:
        InfoBar.success(
            title="",
            content=message,
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP_RIGHT,
            duration=duration_ms,
            parent=parent,
        )

    @staticmethod
    def info(parent: QWidget, message: str, duration_ms: int = 2800) -> None:
        InfoBar.info(
            title="",
            content=message,
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP_RIGHT,
            duration=duration_ms,
            parent=parent,
        )

    @staticmethod
    def warning(parent: QWidget, message: str, duration_ms: int = 4200) -> None:
        InfoBar.warning(
            title="",
            content=message,
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP_RIGHT,
            duration=duration_ms,
            parent=parent,
        )

    @staticmethod
    def error(parent: QWidget, message: str, duration_ms: int = 5500) -> None:
        InfoBar.error(
            title="",
            content=message,
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP_RIGHT,
            duration=duration_ms,
            parent=parent,
        )


class AppFileDialog:
    """Localized native OS open/save file and directory picker helper."""

    @staticmethod
    def open_file(parent: QWidget, title_key: str, file_filter: str, start_dir: str = "") -> str:
        path, _ = QFileDialog.getOpenFileName(
            parent,
            i18n.tr(title_key),
            start_dir,
            file_filter,
        )
        return path

    @staticmethod
    def save_file(parent: QWidget, title_key: str, default_path: str, file_filter: str) -> str:
        path, _ = QFileDialog.getSaveFileName(
            parent,
            i18n.tr(title_key),
            default_path,
            file_filter,
        )
        return path

    @staticmethod
    def pick_directory(parent: QWidget, title_key: str, start_dir: str = "") -> str:
        return QFileDialog.getExistingDirectory(
            parent,
            i18n.tr(title_key),
            start_dir,
        )

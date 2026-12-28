"""Unified App* card containers, setting rows, and smooth scroll areas."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import CardWidget, ScrollArea

from reedear.ui.widgets.typography import AppCaptionLabel, AppSectionLabel


class AppCard(CardWidget):
    """Theme-aware rounded Fluent card container."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent=parent)


class AppSettingRow(CardWidget):
    """Standard setting row card with left title/description and right control slot."""

    def __init__(
        self,
        title_key: str,
        desc_key: str = "",
        control: QWidget | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent=parent)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(18, 14, 18, 14)
        outer.setSpacing(16)

        text_box = QVBoxLayout()
        text_box.setSpacing(3)
        self.title_label = AppSectionLabel(text_key=title_key, parent=self)
        text_box.addWidget(self.title_label)
        if desc_key:
            self.desc_label = AppCaptionLabel(text_key=desc_key, parent=self)
            text_box.addWidget(self.desc_label)
        outer.addLayout(text_box, stretch=1)

        self.right_layout = QHBoxLayout()
        self.right_layout.setSpacing(8)
        outer.addLayout(self.right_layout)
        if control is not None:
            self.right_layout.addWidget(control, alignment=Qt.AlignmentFlag.AlignRight)


class AppScrollArea(ScrollArea):
    """Transparent Fluent smooth scroll container keeping inner viewport synced with theme."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent=parent)
        self.setWidgetResizable(True)
        self.enableTransparentBackground()

    def setWidget(self, widget: QWidget) -> None:
        if not widget.objectName():
            widget.setObjectName("app_scroll_content")
        super().setWidget(widget)
        self.enableTransparentBackground()

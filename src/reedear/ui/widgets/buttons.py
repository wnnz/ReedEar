"""Unified App* button wrappers with live i18n subscription and non-clipping size policies."""

from __future__ import annotations

from PySide6.QtWidgets import QSizePolicy, QWidget
from qfluentwidgets import (
    FluentIconBase,
    PrimaryPushButton,
    PushButton,
    TogglePushButton,
    ToolButton,
)

from reedear.i18n import i18n


class AppButton(PushButton):
    """Standard Fluent button bound to an i18n text_key."""

    def __init__(
        self,
        text_key: str = "",
        icon: FluentIconBase | None = None,
        tooltip_key: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent=parent)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        if icon is not None:
            self.setIcon(icon)
        self._text_key = text_key
        self._tooltip_key = tooltip_key
        self._unsub = i18n.subscribe(self._refresh_i18n)
        self._refresh_i18n(i18n.locale)

    def set_text_key(self, text_key: str) -> None:
        self._text_key = text_key
        self._refresh_i18n(i18n.locale)

    def _refresh_i18n(self, _locale: str) -> None:
        if self._text_key:
            self.setText(i18n.tr(self._text_key))
        if self._tooltip_key:
            self.setToolTip(i18n.tr(self._tooltip_key))
        self.updateGeometry()


class AppPrimaryButton(PrimaryPushButton):
    """Accent-colored primary action button bound to an i18n text_key."""

    def __init__(
        self,
        text_key: str = "",
        icon: FluentIconBase | None = None,
        tooltip_key: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent=parent)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        if icon is not None:
            self.setIcon(icon)
        self._text_key = text_key
        self._tooltip_key = tooltip_key
        self._unsub = i18n.subscribe(self._refresh_i18n)
        self._refresh_i18n(i18n.locale)

    def set_text_key(self, text_key: str) -> None:
        self._text_key = text_key
        self._refresh_i18n(i18n.locale)

    def _refresh_i18n(self, _locale: str) -> None:
        if self._text_key:
            self.setText(i18n.tr(self._text_key))
        if self._tooltip_key:
            self.setToolTip(i18n.tr(self._tooltip_key))
        self.updateGeometry()


class AppToolButton(ToolButton):
    """Compact icon button with live localized tooltip."""

    def __init__(
        self,
        icon: FluentIconBase,
        tooltip_key: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent=parent)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setIcon(icon)
        self._tooltip_key = tooltip_key
        self._unsub = i18n.subscribe(self._refresh_i18n)
        self._refresh_i18n(i18n.locale)

    def _refresh_i18n(self, _locale: str) -> None:
        if self._tooltip_key:
            self.setToolTip(i18n.tr(self._tooltip_key))


class AppToggleButton(TogglePushButton):
    """Checkable Fluent toggle button bound to an i18n text_key."""

    def __init__(
        self,
        text_key: str = "",
        icon: FluentIconBase | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent=parent)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        if icon is not None:
            self.setIcon(icon)
        self._text_key = text_key
        self._unsub = i18n.subscribe(self._refresh_i18n)
        self._refresh_i18n(i18n.locale)

    def _refresh_i18n(self, _locale: str) -> None:
        if self._text_key:
            self.setText(i18n.tr(self._text_key))
        self.updateGeometry()

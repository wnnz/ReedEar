"""Unified App* input controls (Select, Slider, Switch, SpinBox, LineEdit)."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QWidget
from qfluentwidgets import (
    ComboBox,
    DoubleSpinBox,
    LineEdit,
    Slider,
    SpinBox,
    SwitchButton,
)

from reedear.i18n import i18n


class AppSelect(ComboBox):
    """Value-keyed Fluent dropdown that re-translates item labels in place on locale change."""

    value_changed = Signal(str)

    def __init__(
        self,
        options: list[tuple[str, str]] | None = None,
        is_i18n_keys: bool = True,
        compact_width: int = 0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent=parent)
        self._options: list[tuple[str, str]] = []
        self._is_i18n = is_i18n_keys
        self._compact_width = compact_width
        self._syncing = False
        self.currentIndexChanged.connect(self._on_idx_changed)
        self._unsub = i18n.subscribe(self._refresh_i18n)
        if options:
            self.set_options(options, is_i18n_keys=is_i18n_keys)

    def set_options(self, options: list[tuple[str, str]], is_i18n_keys: bool = True) -> None:
        prev_val = self.current_value()
        self._options = list(options)
        self._is_i18n = is_i18n_keys
        self._rebuild_items(prev_val)

    def current_value(self) -> str:
        idx = self.currentIndex()
        if 0 <= idx < len(self._options):
            return self._options[idx][0]
        return ""

    def set_value(self, value: str) -> None:
        for idx, (val, _) in enumerate(self._options):
            if val == value:
                self._syncing = True
                self.setCurrentIndex(idx)
                self._syncing = False
                return

    def _rebuild_items(self, restore_value: str) -> None:
        self._syncing = True
        self.clear()
        target_idx = 0
        for idx, (val, label_or_key) in enumerate(self._options):
            text = i18n.tr(label_or_key) if self._is_i18n else label_or_key
            self.addItem(text, userData=val)
            if val == restore_value:
                target_idx = idx
        if self._options:
            self.setCurrentIndex(target_idx)
        if self._compact_width > 0:
            self.setFixedWidth(self._compact_width)
        self._syncing = False

    def sizeHint(self) -> QSize:
        base = super().sizeHint()
        if self._compact_width > 0:
            return QSize(self._compact_width, base.height())
        return base

    def minimumSizeHint(self) -> QSize:
        base = super().minimumSizeHint()
        if self._compact_width > 0:
            return QSize(self._compact_width, base.height())
        return base

    def _refresh_i18n(self, _locale: str) -> None:
        if self._is_i18n and self._options:
            self._rebuild_items(self.current_value())

    def _on_idx_changed(self, idx: int) -> None:
        if not self._syncing and 0 <= idx < len(self._options):
            self.value_changed.emit(self._options[idx][0])


class AppSlider(Slider):
    """Fluent horizontal slider keeping its circular thumb synced during playback updates."""

    user_seeked = Signal(int)

    def __init__(
        self,
        minimum: int = 0,
        maximum: int = 100,
        value: int = 80,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(Qt.Orientation.Horizontal, parent=parent)
        self._is_scrubbing = False
        self.setRange(minimum, maximum)
        self.setValue(value)
        self._adjustHandlePos()
        self.sliderPressed.connect(self._on_handle_press)
        self.sliderReleased.connect(self._on_handle_release)

    @property
    def is_scrubbing(self) -> bool:
        return self._is_scrubbing

    def set_value_quietly(self, value: int) -> None:
        """Update slider value silently while explicitly moving the circular handle widget."""
        clamped = max(self.minimum(), min(self.maximum(), int(value)))
        if self.value() != clamped:
            self.blockSignals(True)
            self.setValue(clamped)
            self.blockSignals(False)
        self._adjustHandlePos()
        self.update()

    def _on_handle_press(self) -> None:
        self._is_scrubbing = True

    def _on_handle_release(self) -> None:
        if self._is_scrubbing:
            self._is_scrubbing = False
            self.user_seeked.emit(self.value())

    def mousePressEvent(self, e: QMouseEvent) -> None:
        self._is_scrubbing = True
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e: QMouseEvent) -> None:
        was_scrubbing = self._is_scrubbing
        self._is_scrubbing = False
        super().mouseReleaseEvent(e)
        if was_scrubbing:
            self.user_seeked.emit(self.value())


class AppSwitch(SwitchButton):
    """Fluent toggle switch with suppressed indicator text clutter."""

    def __init__(self, checked: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent=parent)
        self.setOnText("")
        self.setOffText("")
        self.setChecked(checked)


class AppSpinBox(SpinBox):
    """Fluent integer spin box."""

    def __init__(
        self,
        minimum: int = -24,
        maximum: int = 24,
        value: int = 0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent=parent)
        self.setRange(minimum, maximum)
        self.setValue(value)


class AppDoubleSpinBox(DoubleSpinBox):
    """Fluent floating-point spin box (e.g. for BPM)."""

    def __init__(
        self,
        minimum: float = 30.0,
        maximum: float = 260.0,
        value: float = 96.0,
        step: float = 1.0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent=parent)
        self.setDecimals(1)
        self.setRange(minimum, maximum)
        self.setSingleStep(step)
        self.setValue(value)


class AppLineEdit(LineEdit):
    """Fluent text input with localized placeholder key."""

    def __init__(
        self,
        placeholder_key: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent=parent)
        self._placeholder_key = placeholder_key
        self._unsub = i18n.subscribe(self._refresh_i18n)
        self._refresh_i18n(i18n.locale)

    def _refresh_i18n(self, _locale: str) -> None:
        if self._placeholder_key:
            self.setPlaceholderText(i18n.tr(self._placeholder_key))

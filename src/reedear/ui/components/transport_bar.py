"""Bottom dual-track audio mixer & playback transport bar using App* widgets."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QWidget
from qfluentwidgets import FluentIcon as FIF

from reedear.ui.widgets import (
    AppButton,
    AppCaptionLabel,
    AppCard,
    AppPrimaryButton,
    AppSelect,
    AppSlider,
)


def _fmt_mmss(sec: float) -> str:
    s = max(0, int(sec))
    return f"{s // 60:02d}:{s % 60:02d}"


class TransportBar(AppCard):
    """Controls play/pause/stop, seek slider, original/harmonica mix volumes, and speed."""

    play_toggled = Signal()
    stop_clicked = Signal()
    seek_changed = Signal(float)
    orig_volume_changed = Signal(float)
    synth_volume_changed = Signal(float)
    speed_changed = Signal(float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent=parent)
        self._duration = 0.0
        self._dragging_seek = False

        row = QHBoxLayout(self)
        row.setContentsMargins(14, 8, 14, 8)
        row.setSpacing(10)

        self.btn_play = AppPrimaryButton("transport.play", icon=FIF.PLAY, parent=self)
        self.btn_stop = AppButton("transport.stop", icon=FIF.CLOSE, parent=self)
        self.lbl_time = AppCaptionLabel(raw_text="00:00 / 00:00", parent=self)

        self.slider_seek = AppSlider(0, 1000, 0, parent=self)
        self.slider_seek.setMinimumWidth(180)

        self.lbl_orig = AppCaptionLabel(text_key="transport.orig_vol", parent=self)
        self.slider_orig = AppSlider(0, 120, 70, parent=self)
        self.slider_orig.setFixedWidth(90)

        self.lbl_synth = AppCaptionLabel(text_key="transport.synth_vol", parent=self)
        self.slider_synth = AppSlider(0, 120, 90, parent=self)
        self.slider_synth.setFixedWidth(90)

        self.lbl_speed = AppCaptionLabel(text_key="transport.speed", parent=self)
        self.sel_speed = AppSelect(
            [("0.5", "0.5x"), ("0.75", "0.75x"), ("1.0", "1.0x"), ("1.25", "1.25x")],
            is_i18n_keys=False,
            parent=self,
        )
        self.sel_speed.set_value("1.0")

        row.addWidget(self.btn_play)
        row.addWidget(self.btn_stop)
        row.addWidget(self.lbl_time)
        row.addWidget(self.slider_seek, stretch=1)
        row.addWidget(self.lbl_orig)
        row.addWidget(self.slider_orig)
        row.addWidget(self.lbl_synth)
        row.addWidget(self.slider_synth)
        row.addWidget(self.lbl_speed)
        row.addWidget(self.sel_speed)

        self.btn_play.clicked.connect(self.play_toggled.emit)
        self.btn_stop.clicked.connect(self.stop_clicked.emit)
        self.slider_seek.sliderPressed.connect(self._on_seek_press)
        self.slider_seek.sliderReleased.connect(self._on_seek_release)
        self.slider_orig.valueChanged.connect(lambda v: self.orig_volume_changed.emit(v / 100.0))
        self.slider_synth.valueChanged.connect(lambda v: self.synth_volume_changed.emit(v / 100.0))
        self.sel_speed.value_changed.connect(lambda v: self.speed_changed.emit(float(v or "1.0")))

    def set_playing_state(self, is_playing: bool) -> None:
        self.btn_play.set_text_key("transport.pause" if is_playing else "transport.play")
        self.btn_play.setIcon(FIF.PAUSE if is_playing else FIF.PLAY)

    def update_position(self, current_sec: float, duration_sec: float) -> None:
        self._duration = max(0.0, duration_sec)
        self.lbl_time.set_raw_text(f"{_fmt_mmss(current_sec)} / {_fmt_mmss(self._duration)}")
        if not self._dragging_seek and self._duration > 0.01:
            pos = int((current_sec / self._duration) * 1000)
            self.slider_seek.blockSignals(True)
            self.slider_seek.setValue(max(0, min(1000, pos)))
            self.slider_seek.blockSignals(False)

    def _on_seek_press(self) -> None:
        self._dragging_seek = True

    def _on_seek_release(self) -> None:
        self._dragging_seek = False
        if self._duration > 0.01:
            target = (self.slider_seek.value() / 1000.0) * self._duration
            self.seek_changed.emit(target)

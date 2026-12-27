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
    AppToggleButton,
)


def _fmt_mmss(sec: float) -> str:
    s = max(0, int(sec))
    return f"{s // 60:02d}:{s % 60:02d}"


class TransportBar(AppCard):
    """Controls play/pause/stop, seek, AB loop, metronome, dual volumes, and pitch-locked speed."""

    play_toggled = Signal()
    stop_clicked = Signal()
    seek_changed = Signal(float)
    ab_loop_toggled = Signal(bool)
    metronome_toggled = Signal(bool)
    orig_volume_changed = Signal(float)
    synth_volume_changed = Signal(float)
    speed_changed = Signal(float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent=parent)
        self._duration = 0.0
        self._dragging_seek = False

        row = QHBoxLayout(self)
        row.setContentsMargins(14, 8, 14, 8)
        row.setSpacing(8)

        self.btn_play = AppPrimaryButton("transport.play", icon=FIF.PLAY, parent=self)
        self.btn_stop = AppButton("transport.stop", icon=FIF.CLOSE, parent=self)
        self.lbl_time = AppCaptionLabel(raw_text="00:00 / 00:00", parent=self, word_wrap=False)

        self.slider_seek = AppSlider(0, 1000, 0, parent=self)
        self.slider_seek.setMinimumWidth(140)

        self.btn_ab = AppToggleButton("transport.ab_loop", icon=FIF.SYNC, parent=self)
        self.btn_metro = AppToggleButton("transport.metronome", parent=self)

        self.lbl_orig = AppCaptionLabel(text_key="transport.orig_vol", parent=self, word_wrap=False)
        self.slider_orig = AppSlider(0, 120, 70, parent=self)
        self.slider_orig.setFixedWidth(82)

        self.lbl_synth = AppCaptionLabel(text_key="transport.synth_vol", parent=self, word_wrap=False)
        self.slider_synth = AppSlider(0, 120, 90, parent=self)
        self.slider_synth.setFixedWidth(82)

        self.lbl_speed = AppCaptionLabel(text_key="transport.speed", parent=self, word_wrap=False)
        self.sel_speed = AppSelect(
            [
                ("0.5", "0.5x"),
                ("0.75", "0.75x"),
                ("1.0", "1.0x"),
                ("1.25", "1.25x"),
                ("1.5", "1.5x"),
            ],
            is_i18n_keys=False,
            parent=self,
        )
        self.sel_speed.set_value("1.0")

        for w in (self.btn_play, self.btn_stop, self.lbl_time):
            row.addWidget(w)
        row.addWidget(self.slider_seek, stretch=1)
        for w in (
            self.btn_ab,
            self.btn_metro,
            self.lbl_orig,
            self.slider_orig,
            self.lbl_synth,
            self.slider_synth,
            self.lbl_speed,
            self.sel_speed,
        ):
            row.addWidget(w)
        self._wire_signals()

    def _wire_signals(self) -> None:
        self.btn_play.clicked.connect(self.play_toggled.emit)
        self.btn_stop.clicked.connect(self.stop_clicked.emit)
        self.btn_ab.clicked.connect(self.ab_loop_toggled.emit)
        self.btn_metro.clicked.connect(self.metronome_toggled.emit)
        self.slider_seek.sliderPressed.connect(self._on_seek_press)
        self.slider_seek.sliderReleased.connect(self._on_seek_release)
        self.slider_orig.valueChanged.connect(lambda v: self.orig_volume_changed.emit(v / 100.0))
        self.slider_synth.valueChanged.connect(lambda v: self.synth_volume_changed.emit(v / 100.0))
        self.sel_speed.value_changed.connect(lambda v: self.speed_changed.emit(float(v or "1.0")))

    def set_playing_state(self, is_playing: bool) -> None:
        self.btn_play.set_text_key("transport.pause" if is_playing else "transport.play")
        self.btn_play.setIcon(FIF.PAUSE if is_playing else FIF.PLAY)

    def set_ab_loop_badge(self, active: bool, start_bar: int = 0, end_bar: int = 0) -> None:
        self.btn_ab.blockSignals(True)
        self.btn_ab.setChecked(active)
        self.btn_ab.blockSignals(False)
        if active and start_bar > 0:
            self.btn_ab.setText(f"AB: {start_bar}–{end_bar}")
        else:
            self.btn_ab._refresh_i18n("")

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

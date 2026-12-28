"""Interactive PyQtGraph audio waveform bar with draggable Beat-1 downbeat marker."""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from reedear.audio.loader import compute_waveform_envelope
from reedear.ui.theme import CanvasPalette, theme_manager
from reedear.ui.widgets import AppCaptionLabel, AppCard


class WaveformBar(AppCard):
    """Displays audio peak envelope, playback cursor, and draggable red Beat-1 marker."""

    beat1_offset_changed = Signal(float)
    seek_requested = Signal(float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent=parent)
        self.setFixedHeight(112)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 6, 12, 8)
        layout.setSpacing(4)

        hdr = QHBoxLayout()
        hdr.setContentsMargins(0, 0, 0, 0)
        hdr.setSpacing(8)
        self.lbl_title = AppCaptionLabel(
            text_key="studio.waveform.title", parent=self, word_wrap=False, shrinkable=True
        )
        self.lbl_beat1 = AppCaptionLabel(
            text_key="studio.waveform.beat1", parent=self, word_wrap=False, sec=0.0
        )
        hdr.addWidget(self.lbl_title, stretch=1)
        hdr.addWidget(self.lbl_beat1)
        layout.addLayout(hdr)

        self.plot = pg.PlotWidget(parent=self)
        self.plot.setMenuEnabled(False)
        self.plot.setMouseEnabled(x=True, y=False)
        self.plot.hideAxis("left")
        self.plot.getPlotItem().setContentsMargins(0, 0, 0, 0)
        self.plot.setYRange(-1.05, 1.05)

        self._pos_curve = self.plot.plot([], [], fillLevel=0.0)
        self._neg_curve = self.plot.plot([], [], fillLevel=0.0)

        self._beat1_line = pg.InfiniteLine(pos=0.0, angle=90, movable=True)
        self._beat1_line.sigPositionChangeFinished.connect(self._on_beat1_dragged)
        self.plot.addItem(self._beat1_line)

        self._play_line = pg.InfiniteLine(pos=0.0, angle=90, movable=False)
        self.plot.addItem(self._play_line)
        self.plot.scene().sigMouseClicked.connect(self._on_plot_clicked)
        layout.addWidget(self.plot, stretch=1)

        theme_manager.theme_changed.connect(self._apply_palette)
        self._apply_palette(theme_manager.palette)

    def _apply_palette(self, palette: CanvasPalette) -> None:
        self.plot.setBackground(palette.paper_bg)
        pen = pg.mkPen(color=palette.waveform_line, width=1.1)
        brush = pg.mkBrush(palette.waveform_fill + "66")
        self._pos_curve.setPen(pen)
        self._pos_curve.setBrush(brush)
        self._neg_curve.setPen(pen)
        self._neg_curve.setBrush(brush)
        self._beat1_line.setPen(pg.mkPen(color=palette.out_of_range_ink, width=2.0))
        self._play_line.setPen(pg.mkPen(color=palette.accent, width=1.8))
        self.plot.getAxis("bottom").setTextPen(palette.secondary_ink)

    def set_audio_waveform(
        self,
        audio: np.ndarray | None,
        sr: int,
        beat1_sec: float = 0.0,
    ) -> None:
        if audio is None or len(audio) == 0:
            self._pos_curve.setData([], [])
            self._neg_curve.setData([], [])
        else:
            times, peaks = compute_waveform_envelope(audio, sr)
            max_p = max(0.05, float(np.max(peaks)))
            norm = peaks / max_p
            self._pos_curve.setData(times, norm)
            self._neg_curve.setData(times, -norm)
            self.plot.setXRange(0.0, max(5.0, float(times[-1])), padding=0.01)
        self.set_beat1_marker(beat1_sec)

    def set_beat1_marker(self, sec: float) -> None:
        clamped = max(0.0, float(sec))
        self._beat1_line.setPos(clamped)
        self.lbl_beat1.set_text_key("studio.waveform.beat1", sec=clamped)

    def set_playhead_sec(self, sec: float) -> None:
        self._play_line.setPos(max(0.0, float(sec)))

    def _on_beat1_dragged(self) -> None:
        val = max(0.0, float(self._beat1_line.value()))
        self._beat1_line.setPos(val)
        self.lbl_beat1.set_text_key("studio.waveform.beat1", sec=val)
        self.beat1_offset_changed.emit(round(val, 3))

    def _on_plot_clicked(self, ev: object) -> None:
        try:
            pos = ev.scenePos()  # type: ignore[attr-defined]
            if self.plot.sceneBoundingRect().contains(pos):
                mp = self.plot.getPlotItem().vb.mapSceneToView(pos)
                if mp.x() >= 0.0:
                    self.seek_requested.emit(float(mp.x()))
        except (AttributeError, RuntimeError, TypeError):
            return

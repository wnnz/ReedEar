"""Primary Score Studio page orchestrating transcription, Jianpu canvas, waveform, and audio."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import QTimer, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import FluentIcon as FIF

from reedear.audio.player import DualTrackPlayer
from reedear.audio.synth import synthesize_score_audio
from reedear.config import ConfigStore
from reedear.engines.hardware import detect_hardware_status
from reedear.i18n import i18n, tr
from reedear.models.raw import RawNoteEvent, TranscribeOptions
from reedear.models.score import ScoreDocument
from reedear.theory.demo_catalog import DEMO_IDS, build_demo_by_id
from reedear.theory.harmonica_range import adapt_score_to_harmonica, diagnose_and_mark_range
from reedear.theory.key_detector import refresh_score_pitches
from reedear.ui.canvas import JianpuScoreView
from reedear.ui.components import NoteInspectorBar, StudioToolbar, TransportBar, WaveformBar
from reedear.ui.pages.studio_io import (
    apply_doc_mutation,
    load_saved_project_bundle,
    prompt_and_save_project,
    requantize_from_raw,
    save_autosave_draft,
)
from reedear.ui.pages.studio_wiring import wire_studio_canvas_and_transport, wire_studio_toolbar
from reedear.ui.widgets import AppButton, AppCaptionLabel, AppFileDialog, AppProgressBar, AppToast
from reedear.ui.workers import SynthRefreshWorker, TranscribeWorker, TranscriptionJobOutput

_DEMO_KEYS = {"childhood": "score.demo_title", "vocal_pop": "score.demo_pop_title", "anime_waltz": "score.demo_waltz_title"}


class StudioPage(QWidget):
    """Main interactive Digital Jianpu transcription & editing studio."""

    project_saved = Signal()

    def __init__(self, store: ConfigStore, parent: QWidget | None = None) -> None:
        super().__init__(parent=parent)
        self.setObjectName("studio_page")
        self.setAcceptDrops(True)
        self._store = store
        self._hw = detect_hardware_status()
        self.player = DualTrackPlayer(sr=44100)
        self._orig_audio: np.ndarray | None = None
        self._raw_notes: list[RawNoteEvent] = []
        self._stem_candidates: dict[str, list[RawNoteEvent]] = {}
        self._current_media_path = ""
        self._demo_idx = -1
        self._worker: TranscribeWorker | None = None
        self._synth_worker: SynthRefreshWorker | None = None
        self._syncing = False

        self._build_ui()
        wire_studio_toolbar(self)
        wire_studio_canvas_and_transport(self)
        self._unsub_i18n = i18n.subscribe(self._on_locale_switched)

        self._timer = QTimer(self)
        self._timer.setInterval(20)
        self._timer.timeout.connect(self._on_playback_tick)
        self._timer.start()
        self.load_demo(show_toast=False)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(8)
        self.toolbar = StudioToolbar(self)
        self.toolbar.sel_engine.set_value(self._store.config.default_engine)
        self.toolbar.sel_harmonica.set_value(self._store.config.default_harmonica)
        self.toolbar.sel_notation.set_value(self._store.config.notation_mode)

        prog_row = QHBoxLayout()
        self.progress_bar = AppProgressBar(self)
        self.progress_bar.setVisible(False)
        self.btn_cancel = AppButton("studio.btn.cancel", icon=FIF.CLOSE, parent=self)
        self.btn_cancel.setVisible(False)
        self.btn_cancel.clicked.connect(self._cancel_transcription)
        prog_row.addWidget(self.progress_bar, stretch=1)
        prog_row.addWidget(self.btn_cancel)

        self.lbl_status = AppCaptionLabel(
            text_key="studio.waveform.empty", parent=self, word_wrap=False, hw=self._hw.badge_text(i18n.locale)
        )
        self.waveform = WaveformBar(self)
        self.score_view = JianpuScoreView(self)
        self.inspector = NoteInspectorBar(self)
        self.transport = TransportBar(self)

        root.addWidget(self.toolbar)
        root.addLayout(prog_row)
        root.addWidget(self.lbl_status)
        root.addWidget(self.waveform)
        root.addWidget(self.score_view, stretch=1)
        root.addWidget(self.inspector)
        root.addWidget(self.transport)

    def _on_locale_switched(self, locale: str) -> None:
        if self._worker is None or not self._worker.isRunning():
            self.lbl_status.set_text_key("studio.waveform.empty", hw=self._hw.badge_text(locale))
        self.score_view.rebuild_layout()

    def load_demo(self, show_toast: bool = False) -> None:
        self.player.stop()
        self._demo_idx = (self._demo_idx + 1) % len(DEMO_IDS)
        demo_id = DEMO_IDS[self._demo_idx]
        doc = build_demo_by_id(demo_id, title_override=tr(_DEMO_KEYS[demo_id]))
        doc.harmonica_preset = self.toolbar.sel_harmonica.current_value() or "chromatic_12"
        doc.notation_mode = self.toolbar.sel_notation.current_value() or "movable_do"
        refresh_score_pitches(doc)
        self._orig_audio, self._raw_notes, self._stem_candidates = None, [], {}
        synth = synthesize_score_audio(doc, sr=44100, soundfont_path=self._store.config.soundfont_path)
        self._sync_player_with_doc(doc, None, synth)
        self._apply_document(doc)
        if show_toast:
            AppToast.info(self, tr("toast.demo_switched", idx=self._demo_idx + 1, total=len(DEMO_IDS), title=doc.title))

    def _sync_player_with_doc(self, doc: ScoreDocument, orig: np.ndarray | None, synth: np.ndarray) -> None:
        self.player.set_ab_loop(None)
        self.transport.set_ab_loop_badge(False)
        self.player.configure_metronome_grid(doc.bpm, doc.beats_per_bar, doc.beat_unit, doc.first_downbeat_sec)
        self.player.set_tracks(orig, synth)
        self.waveform.set_audio_waveform(orig if orig is not None else synth, 44100, doc.first_downbeat_sec)

    def open_file_path(self, file_path: str) -> None:
        p = Path(file_path)
        if not p.exists():
            return
        if p.name.endswith(".reedear.json") or p.suffix.lower() == ".json":
            doc, self._raw_notes, self._stem_candidates, orig = load_saved_project_bundle(p)
            self._orig_audio, self._current_media_path = orig, doc.audio_path
            synth = synthesize_score_audio(doc, 44100, self._store.config.soundfont_path)
            self._sync_player_with_doc(doc, orig, synth)
            self._apply_document(doc)
            return
        self._current_media_path = str(p)
        self._start_transcription(str(p))

    def _start_transcription(self, media_path: str) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        self.player.stop()
        cfg = self._store.config
        opts = TranscribeOptions(
            engine_id=self.toolbar.sel_engine.current_value() or cfg.default_engine,
            time_signature=self.toolbar.sel_meter.current_value() or "4/4",
            extract_lyrics=cfg.extract_lyrics,
        )
        self.progress_bar.setValue(2)
        self.progress_bar.setVisible(True)
        self.btn_cancel.setVisible(True)
        self._worker = TranscribeWorker(
            media_path, opts, cfg.resolved_models_dir(),
            self.toolbar.sel_notation.current_value() or cfg.notation_mode,
            self.toolbar.sel_harmonica.current_value() or cfg.default_harmonica,
            cfg.auto_fold_octaves, cfg.soundfont_path,
        )
        self._worker.progress.connect(
            lambda p, m: (self.progress_bar.setValue(p), self.lbl_status.set_text_key("toast.transcribing", msg=m, pct=p))
        )
        self._worker.finished_ok.connect(self._on_worker_done)
        self._worker.cancelled.connect(self._on_worker_cancelled)
        self._worker.failed.connect(self._on_worker_failed)
        self._worker.start()

    def _cancel_transcription(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()

    def _hide_progress(self) -> None:
        self.progress_bar.setVisible(False)
        self.btn_cancel.setVisible(False)

    def _on_worker_done(self, out: TranscriptionJobOutput) -> None:
        self._hide_progress()
        self._orig_audio, self._raw_notes = out.orig_audio, out.raw_result.notes
        self._stem_candidates = out.raw_result.stem_candidates
        self._sync_player_with_doc(out.score, out.orig_audio, out.synth_audio)
        self._apply_document(out.score)
        save_autosave_draft(self._store, out.score, self._raw_notes, self._stem_candidates)
        msg = tr("toast.transcribe_done", measures=len(out.score.measures))
        self.lbl_status.set_raw_text(msg)
        AppToast.success(self, msg)

    def _on_worker_cancelled(self) -> None:
        self._hide_progress()
        self.lbl_status.set_text_key("studio.waveform.empty", hw=self._hw.badge_text(i18n.locale))
        AppToast.info(self, tr("toast.transcribe_cancelled"))

    def _on_worker_failed(self, err: str) -> None:
        self._hide_progress()
        AppToast.error(self, tr("toast.transcribe_error", err=err))

    def _apply_document(self, doc: ScoreDocument) -> None:
        self._syncing = True
        self.toolbar.sel_key.set_value(doc.key_signature)
        self.toolbar.sel_meter.set_value(f"{doc.beats_per_bar}/{doc.beat_unit}")
        self.toolbar.spin_bpm.setValue(doc.bpm)
        self.toolbar.sel_harmonica.set_value(doc.harmonica_preset)
        self.toolbar.sel_notation.set_value(doc.notation_mode)
        self.toolbar.btn_slide.setChecked(doc.show_chromatic_slide)
        self._syncing = False
        self.inspector.update_range_diagnosis(diagnose_and_mark_range(doc))
        self.inspector.set_available_stems(sorted(self._stem_candidates.keys()))
        self.score_view.set_document(doc)

    def _on_score_edited(self) -> None:
        self._mutate_doc(resynth=True)
        save_autosave_draft(self._store, self.score_view.document, self._raw_notes, self._stem_candidates)

    def _mutate_doc(
        self, harmonica: str = "", notation: str = "", key_sig: str = "",
        bpm: float = 0.0, transpose: int = 0, slide_marks: bool | None = None, resynth: bool = False,
    ) -> None:
        if self._syncing or (doc := self.score_view.document) is None:
            return
        apply_doc_mutation(doc, harmonica, notation, key_sig, bpm, transpose, slide_marks)
        self.inspector.update_range_diagnosis(diagnose_and_mark_range(doc))
        self.score_view.rebuild_layout()
        if resynth:
            self.player.configure_metronome_grid(doc.bpm, doc.beats_per_bar, doc.beat_unit, doc.first_downbeat_sec)
            min_len = len(self._orig_audio) if self._orig_audio is not None else 0
            self._synth_worker = SynthRefreshWorker(doc, 44100, self._store.config.soundfont_path, min_len)
            self._synth_worker.finished_ok.connect(lambda s: self.player.set_tracks(self._orig_audio, s))
            self._synth_worker.start()

    def _on_meter_requantize(self, _val: object = None) -> None:
        if self._syncing or not self._raw_notes or (doc := self.score_view.document) is None:
            return
        self._apply_document(requantize_from_raw(doc, self._raw_notes, self.toolbar.sel_meter.current_value()))
        self._mutate_doc(resynth=True)

    def _on_beat1_changed(self, sec: float) -> None:
        if doc := self.score_view.document:
            doc.first_downbeat_sec = sec
            self._on_meter_requantize()

    def _on_note_time_clicked(self, sec: float) -> None:
        if not self.player.is_playing:
            self.player.seek(sec)
            self.waveform.set_playhead_sec(sec)

    def _apply_auto_range(self) -> None:
        if doc := self.score_view.document:
            adapt_score_to_harmonica(doc, doc.harmonica_preset)
            self._on_score_edited()
            AppToast.success(self, tr("toast.range_adapted"))

    def _on_stem_switch(self, stem_name: str) -> None:
        if notes := self._stem_candidates.get(stem_name, []):
            self.score_view.switch_selected_measures_stem(notes)

    def _retranscribe_current(self) -> None:
        if self._current_media_path and Path(self._current_media_path).exists():
            self._start_transcription(self._current_media_path)

    def _prompt_import_media(self) -> None:
        flt = "Media & Projects (*.mp3 *.wav *.flac *.ogg *.m4a *.mp4 *.mkv *.mid *.midi *.json)"
        if path := AppFileDialog.open_file(self, "dialog.open_media", flt):
            self.open_file_path(path)

    def _save_project(self) -> None:
        if prompt_and_save_project(self, self._store, self.score_view.document, self._raw_notes, self._stem_candidates):
            self.project_saved.emit()

    def _toggle_play(self) -> None:
        self.player.pause() if self.player.is_playing else self.player.play()
        self.transport.set_playing_state(self.player.is_playing)

    def _stop_play(self) -> None:
        self.player.stop()
        self.transport.set_playing_state(False)
        cur = self.player.current_time_sec
        self.score_view.set_playhead_time(cur, visible=False)
        self.waveform.set_playhead_sec(cur)

    def _on_playback_tick(self) -> None:
        cur, dur, playing = self.player.current_time_sec, self.player.duration_sec, self.player.is_playing
        self.transport.set_playing_state(playing)
        self.transport.update_position(cur, dur)
        if playing:
            self.waveform.set_playhead_sec(cur)
            self.score_view.set_playhead_time(cur, visible=True)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        if (urls := event.mimeData().urls()) and (local := urls[0].toLocalFile()):
            self.open_file_path(local)

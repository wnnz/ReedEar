"""Primary Score Studio page orchestrating transcription, Jianpu canvas, waveform, and audio."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import QTimer, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QVBoxLayout, QWidget

from reedear.audio.player import DualTrackPlayer
from reedear.audio.synth import synthesize_score_audio
from reedear.config import ConfigStore
from reedear.i18n import i18n, tr
from reedear.models.raw import RawNoteEvent, TranscribeOptions
from reedear.models.score import ScoreDocument
from reedear.theory.harmonica_range import (
    adapt_score_to_harmonica,
    build_demo_score,
    diagnose_and_mark_range,
)
from reedear.theory.key_detector import refresh_score_pitches
from reedear.ui.canvas import JianpuScoreView
from reedear.ui.components import NoteInspectorBar, StudioToolbar, TransportBar, WaveformBar
from reedear.ui.pages.studio_io import (
    apply_doc_mutation,
    load_saved_project_bundle,
    prompt_and_save_project,
    prompt_export_format,
    requantize_from_raw,
)
from reedear.ui.widgets import AppCaptionLabel, AppFileDialog, AppProgressBar, AppToast
from reedear.ui.workers import SynthRefreshWorker, TranscribeWorker, TranscriptionJobOutput


class StudioPage(QWidget):
    """Main interactive Digital Jianpu transcription & editing studio."""

    project_saved = Signal()

    def __init__(self, store: ConfigStore, parent: QWidget | None = None) -> None:
        super().__init__(parent=parent)
        self.setObjectName("studio_page")
        self.setAcceptDrops(True)
        self._store = store
        self.player = DualTrackPlayer(sr=44100)
        self._orig_audio: np.ndarray | None = None
        self._raw_notes: list[RawNoteEvent] = []
        self._stem_candidates: dict[str, list[RawNoteEvent]] = {}
        self._current_media_path = ""
        self._worker: TranscribeWorker | None = None
        self._synth_worker: SynthRefreshWorker | None = None
        self._syncing = False

        self._build_ui()
        self._wire_toolbar_signals()
        self._wire_canvas_and_transport_signals()
        self._unsub_i18n = i18n.subscribe(lambda _: self.score_view.rebuild_layout())

        self._timer = QTimer(self)
        self._timer.setInterval(20)
        self._timer.timeout.connect(self._on_playback_tick)
        self._timer.start()
        self.load_demo()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(8)
        self.toolbar = StudioToolbar(self)
        self.toolbar.sel_engine.set_value(self._store.config.default_engine)
        self.toolbar.sel_harmonica.set_value(self._store.config.default_harmonica)
        self.toolbar.sel_notation.set_value(self._store.config.notation_mode)

        self.progress_bar = AppProgressBar(self)
        self.progress_bar.setVisible(False)
        self.lbl_status = AppCaptionLabel(text_key="studio.waveform.empty", parent=self)
        self.waveform = WaveformBar(self)
        self.score_view = JianpuScoreView(self)
        self.inspector = NoteInspectorBar(self)
        self.transport = TransportBar(self)

        for w in (self.toolbar, self.progress_bar, self.lbl_status, self.waveform):
            root.addWidget(w)
        root.addWidget(self.score_view, stretch=1)
        root.addWidget(self.inspector)
        root.addWidget(self.transport)

    def _wire_toolbar_signals(self) -> None:
        tb = self.toolbar
        tb.import_clicked.connect(self._prompt_import_media)
        tb.demo_clicked.connect(self.load_demo)
        tb.retranscribe_clicked.connect(self._retranscribe_current)
        tb.auto_range_clicked.connect(self._apply_auto_range)
        tb.save_project_clicked.connect(self._save_project)
        for fmt, sig in (
            ("pdf", tb.export_pdf_clicked),
            ("svg", tb.export_svg_clicked),
            ("png", tb.export_png_clicked),
            ("midi", tb.export_midi_clicked),
        ):
            sig.connect(lambda f=fmt: prompt_export_format(self, self.score_view.document, f))
        tb.undo_clicked.connect(self.score_view.undo_stack.undo)
        tb.redo_clicked.connect(self.score_view.undo_stack.redo)
        tb.zoom_in_clicked.connect(lambda: self.score_view.zoom_by(1.15))
        tb.zoom_out_clicked.connect(lambda: self.score_view.zoom_by(1.0 / 1.15))
        tb.zoom_reset_clicked.connect(self.score_view.reset_zoom)
        tb.harmonica_changed.connect(lambda p: self._mutate_doc(harmonica=p))
        tb.notation_changed.connect(lambda m: self._mutate_doc(notation=m))
        tb.key_changed.connect(lambda k: self._mutate_doc(key_sig=k))
        tb.bpm_changed.connect(lambda b: self._mutate_doc(bpm=b, resynth=True))
        tb.meter_changed.connect(self._on_meter_requantize)
        tb.transpose_requested.connect(lambda d: self._mutate_doc(transpose=d, resynth=True))

    def _wire_canvas_and_transport_signals(self) -> None:
        self.waveform.beat1_offset_changed.connect(self._on_beat1_changed)
        self.waveform.seek_requested.connect(self.player.seek)
        self.score_view.selection_changed.connect(self.inspector.update_selection)
        self.score_view.note_audition_requested.connect(self.player.preview_note)
        self.score_view.score_modified.connect(lambda: self._mutate_doc(resynth=True))
        self.inspector.pitch_shift_clicked.connect(self.score_view.shift_selected_pitch)
        self.inspector.rest_clicked.connect(self.score_view.set_selected_rest)
        self.inspector.lyric_submitted.connect(self.score_view.update_selected_lyric)
        self.inspector.stem_switch_requested.connect(self._on_stem_switch)
        self.transport.play_toggled.connect(self._toggle_play)
        self.transport.stop_clicked.connect(self._stop_play)
        self.transport.seek_changed.connect(self.player.seek)
        self.transport.orig_volume_changed.connect(lambda v: setattr(self.player, "orig_volume", v))
        self.transport.synth_volume_changed.connect(lambda v: setattr(self.player, "synth_volume", v))
        self.transport.speed_changed.connect(lambda s: setattr(self.player, "speed", s))

    def load_demo(self) -> None:
        self.player.stop()
        doc = build_demo_score(title=tr("score.demo_title"))
        doc.harmonica_preset = self.toolbar.sel_harmonica.current_value() or "chromatic_12"
        doc.notation_mode = self.toolbar.sel_notation.current_value() or "movable_do"
        refresh_score_pitches(doc)
        self._orig_audio, self._raw_notes, self._stem_candidates = None, [], {}
        synth = synthesize_score_audio(doc, sr=44100, soundfont_path=self._store.config.soundfont_path)
        self.player.set_tracks(None, synth)
        self.waveform.set_audio_waveform(synth, 44100, doc.first_downbeat_sec)
        self._apply_document(doc)

    def open_file_path(self, file_path: str) -> None:
        p = Path(file_path)
        if not p.exists():
            return
        if p.name.endswith(".reedear.json") or p.suffix.lower() == ".json":
            doc, raw_n, stems, orig = load_saved_project_bundle(p)
            self._raw_notes, self._stem_candidates = raw_n, stems
            self._orig_audio, self._current_media_path = orig, doc.audio_path
            synth = synthesize_score_audio(doc, 44100, self._store.config.soundfont_path)
            self.player.set_tracks(orig, synth)
            self.waveform.set_audio_waveform(orig if orig is not None else synth, 44100, doc.first_downbeat_sec)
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
        self._worker.failed.connect(self._on_worker_failed)
        self._worker.start()

    def _on_worker_done(self, out: TranscriptionJobOutput) -> None:
        self.progress_bar.setVisible(False)
        self._orig_audio, self._raw_notes = out.orig_audio, out.raw_result.notes
        self._stem_candidates = out.raw_result.stem_candidates
        self.player.set_tracks(out.orig_audio, out.synth_audio)
        src = out.orig_audio if out.orig_audio is not None else out.synth_audio
        self.waveform.set_audio_waveform(src, out.sr, out.score.first_downbeat_sec)
        self._apply_document(out.score)
        msg = tr("toast.transcribe_done", measures=len(out.score.measures))
        self.lbl_status.set_raw_text(msg)
        AppToast.success(self, msg)

    def _on_worker_failed(self, err: str) -> None:
        self.progress_bar.setVisible(False)
        AppToast.error(self, tr("toast.transcribe_error", err=err))

    def _apply_document(self, doc: ScoreDocument) -> None:
        self._syncing = True
        self.toolbar.sel_key.set_value(doc.key_signature)
        self.toolbar.sel_meter.set_value(f"{doc.beats_per_bar}/{doc.beat_unit}")
        self.toolbar.spin_bpm.setValue(doc.bpm)
        self.toolbar.sel_harmonica.set_value(doc.harmonica_preset)
        self.toolbar.sel_notation.set_value(doc.notation_mode)
        self._syncing = False
        self.inspector.update_range_diagnosis(diagnose_and_mark_range(doc))
        self.inspector.set_available_stems(sorted(self._stem_candidates.keys()))
        self.score_view.set_document(doc)

    def _mutate_doc(
        self,
        harmonica: str = "",
        notation: str = "",
        key_sig: str = "",
        bpm: float = 0.0,
        transpose: int = 0,
        resynth: bool = False,
    ) -> None:
        if self._syncing or (doc := self.score_view.document) is None:
            return
        apply_doc_mutation(doc, harmonica, notation, key_sig, bpm, transpose)
        self.inspector.update_range_diagnosis(diagnose_and_mark_range(doc))
        self.score_view.rebuild_layout()
        if resynth:
            self._refresh_synth_async()

    def _refresh_synth_async(self) -> None:
        if doc := self.score_view.document:
            min_len = len(self._orig_audio) if self._orig_audio is not None else 0
            self._synth_worker = SynthRefreshWorker(doc, 44100, self._store.config.soundfont_path, min_len)
            self._synth_worker.finished_ok.connect(lambda s: self.player.set_tracks(self._orig_audio, s))
            self._synth_worker.start()

    def _on_meter_requantize(self, _val: object = None) -> None:
        if self._syncing or not self._raw_notes or (doc := self.score_view.document) is None:
            return
        new_doc = requantize_from_raw(doc, self._raw_notes, self.toolbar.sel_meter.current_value())
        self._apply_document(new_doc)
        self._refresh_synth_async()

    def _on_beat1_changed(self, sec: float) -> None:
        if doc := self.score_view.document:
            doc.first_downbeat_sec = sec
            self._on_meter_requantize()

    def _apply_auto_range(self) -> None:
        if doc := self.score_view.document:
            adapt_score_to_harmonica(doc, doc.harmonica_preset)
            self._mutate_doc(resynth=True)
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
        self.score_view.set_playhead_time(0.0, visible=False)
        self.waveform.set_playhead_sec(0.0)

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

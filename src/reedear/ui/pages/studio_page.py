"""Primary Score Studio page bound to active song projects with automatic persistence."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import QTimer, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QKeyEvent
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import FluentIcon as FIF

from reedear.audio.instruments import get_instrument_spec
from reedear.audio.player import DualTrackPlayer
from reedear.audio.synth import synthesize_score_audio
from reedear.config import ConfigStore
from reedear.engines.hardware import detect_hardware_status, set_preferred_compute_device
from reedear.i18n import i18n, tr
from reedear.models.raw import RawNoteEvent
from reedear.models.score import ScoreDocument
from reedear.theory.harmonica_range import adapt_score_to_harmonica, diagnose_and_mark_range
from reedear.ui.canvas import JianpuScoreView
from reedear.ui.components import NoteInspectorBar, StudioToolbar, TransportBar, WaveformBar
from reedear.ui.pages import studio_io, studio_voices, studio_wiring
from reedear.ui.widgets import AppButton, AppCaptionLabel, AppFileDialog, AppProgressBar, AppToast
from reedear.ui.workers import SynthRefreshWorker, TranscribeWorker


class StudioPage(QWidget):
    """Main interactive Digital Jianpu transcription & editing studio."""

    project_saved = Signal()
    back_to_library_requested = Signal()
    instrument_changed = Signal(str)

    def __init__(self, store: ConfigStore, parent: QWidget | None = None) -> None:
        super().__init__(parent=parent)
        self.setObjectName("studio_page")
        self.setAcceptDrops(True)
        self._store = store
        self._hw = detect_hardware_status()
        self.player = DualTrackPlayer(sr=44100)
        self._active_project_file: Path | None = None
        self._orig_audio: np.ndarray | None = None
        self._raw_notes: list[RawNoteEvent] = []
        self._stem_candidates: dict[str, list[RawNoteEvent]] = {}
        self._current_media_path = ""
        self._demo_idx = -1
        self._worker: TranscribeWorker | None = None
        self._synth_worker: SynthRefreshWorker | None = None
        self._syncing = False

        self._build_ui()
        studio_wiring.wire_studio_toolbar(self)
        studio_wiring.wire_studio_canvas_and_transport(self)
        self._unsub_i18n = i18n.subscribe(self._on_locale_switched)

        self._timer = QTimer(self)
        self._timer.setInterval(20)
        self._timer.timeout.connect(self._on_playback_tick)
        self._timer.start()
        self.load_demo(show_toast=False)

    @property
    def active_project_file(self) -> Path | None:
        return self._active_project_file

    def refresh_engine_choices(self, preferred: str = "") -> None:
        self.toolbar.refresh_engine_options(self._store.config.resolved_models_dir(), preferred)

    def current_model_label(self) -> str:
        return self.toolbar.sel_engine.currentText() or self._store.config.default_engine

    def _on_engine_changed(self, engine_id: str) -> None:
        if engine_id:
            self._store.config.default_engine = engine_id  # type: ignore[assignment]
            self._store.save()
        if self._worker is None or not self._worker.isRunning():
            self._refresh_status_banner()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 8, 12, 8)
        root.setSpacing(6)
        self.toolbar = StudioToolbar(self)
        self.refresh_engine_choices(self._store.config.default_engine)
        self.toolbar.sel_harmonica.set_value(self._store.config.default_harmonica)
        self.toolbar.sel_notation.set_value(self._store.config.notation_mode)

        prog_row = QHBoxLayout()
        prog_row.setContentsMargins(0, 0, 0, 0)
        prog_row.setSpacing(8)
        self.progress_bar = AppProgressBar(self)
        self.progress_bar.setVisible(False)
        self.btn_cancel = AppButton("studio.btn.cancel", icon=FIF.CLOSE, parent=self)
        self.btn_cancel.setVisible(False)
        self.btn_cancel.clicked.connect(self._cancel_transcription)
        prog_row.addWidget(self.progress_bar, stretch=1)
        prog_row.addWidget(self.btn_cancel)

        self.lbl_status = AppCaptionLabel(parent=self, word_wrap=False, shrinkable=True)
        self.waveform = WaveformBar(self)
        self.score_view = JianpuScoreView(self)
        self.inspector = NoteInspectorBar(self)
        self.transport = TransportBar(self)
        self.transport.sel_instrument.set_value(self._store.config.midi_instrument)

        root.addWidget(self.toolbar)
        root.addLayout(prog_row)
        root.addWidget(self.lbl_status)
        root.addWidget(self.waveform)
        root.addWidget(self.score_view, stretch=1)
        root.addWidget(self.inspector)
        root.addWidget(self.transport)

    def _refresh_status_banner(self) -> None:
        set_preferred_compute_device(self._store.config.compute_device)
        hw_txt = self._hw.badge_text(i18n.locale)
        if self._active_project_file is not None and (doc := self.score_view.document) is not None:
            self.lbl_status.set_text_key(
                "studio.project_active", title=doc.title, model=self.current_model_label(), hw=hw_txt
            )
        else:
            self.lbl_status.set_text_key("studio.waveform.empty", hw=hw_txt)

    def _on_locale_switched(self, _locale: str) -> None:
        if self._worker is None or not self._worker.isRunning():
            self._refresh_status_banner()
        studio_voices.sync_studio_voice_selectors(self)
        self.score_view.rebuild_layout()

    def flush_active_project(self) -> None:
        if self._active_project_file is not None:
            studio_io.persist_active_or_draft(self._store, self._active_project_file, self.score_view.document, self._raw_notes, self._stem_candidates)

    def load_demo(self, show_toast: bool = False) -> None:
        studio_wiring.cycle_studio_demo(self, show_toast=show_toast)

    def open_created_project(self, proj_file: str, media_path: str, engine_id: str) -> None:
        if engine_id:
            self.toolbar.sel_engine.set_value(engine_id)
        self.open_file_path(proj_file)
        if media_path and Path(media_path).exists():
            self._current_media_path = media_path
            studio_wiring.launch_studio_transcription(self, media_path)

    def open_file_path(self, file_path: str) -> None:
        p = Path(file_path)
        if not p.exists():
            return
        if p.name.endswith(".reedear.json") or p.suffix.lower() == ".json":
            self.flush_active_project()
            self._active_project_file = p.resolve()
            self._store.config.add_recent_project(str(self._active_project_file))
            self._store.save()
            doc, self._raw_notes, self._stem_candidates, orig = studio_io.load_saved_project_bundle(p)
            self._orig_audio, self._current_media_path = orig, doc.audio_path
            synth = synthesize_score_audio(
                doc, 44100, self._store.config.soundfont_path, 0, self._store.config.midi_instrument
            )
            studio_wiring.sync_player_tracks(self, doc, orig, synth)
            self._apply_document(doc)
            self._refresh_status_banner()
            return
        proj_file, staged = studio_io.stage_media_into_project(
            self._store, self._active_project_file, str(p),
            self.toolbar.sel_harmonica.current_value() or self._store.config.default_harmonica,
            self.toolbar.sel_notation.current_value() or self._store.config.notation_mode,
        )
        self._active_project_file, self._current_media_path = proj_file, staged
        self.project_saved.emit()
        studio_wiring.launch_studio_transcription(self, staged)

    def _cancel_transcription(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()

    def _end_worker_with_toast(self, key: str, err: str = "") -> None:
        self.progress_bar.setVisible(False)
        self.btn_cancel.setVisible(False)
        self._refresh_status_banner()
        AppToast.error(self, tr(key, err=err)) if err else AppToast.info(self, tr(key))

    def _apply_document(self, doc: ScoreDocument) -> None:
        studio_wiring.apply_doc_to_studio_views(self, doc, sorted(self._stem_candidates.keys()))

    def _on_score_edited(self) -> None:
        self._mutate_doc(resynth=True)
        self._refresh_status_banner()

    def _mutate_doc(
        self, harmonica: str = "", notation: str = "", key_sig: str = "",
        bpm: float = 0.0, transpose: int = 0, slide_marks: bool | None = None, resynth: bool = False,
    ) -> None:
        if self._syncing or (doc := self.score_view.document) is None:
            return
        studio_io.apply_doc_mutation(doc, harmonica, notation, key_sig, bpm, transpose, slide_marks)
        self.inspector.update_range_diagnosis(diagnose_and_mark_range(doc))
        self.score_view.rebuild_layout()
        studio_io.persist_active_or_draft(
            self._store, self._active_project_file, doc, self._raw_notes, self._stem_candidates
        )
        if self._active_project_file is not None:
            self.project_saved.emit()
        if resynth:
            self.player.harmonica_preset = doc.harmonica_preset
            self.player.configure_metronome_grid(doc.bpm, doc.beats_per_bar, doc.beat_unit, doc.first_downbeat_sec)
            min_len = len(self._orig_audio) if self._orig_audio is not None else 0
            self._synth_worker = SynthRefreshWorker(
                doc, 44100, self._store.config.soundfont_path, min_len, self._store.config.midi_instrument
            )
            self._synth_worker.finished_ok.connect(lambda s: self.player.set_tracks(self._orig_audio, s))
            self._synth_worker.start()

    def set_midi_instrument(self, instrument_id: str) -> None:
        inst = get_instrument_spec(instrument_id).instrument_id
        self._store.config.midi_instrument = inst  # type: ignore[assignment]
        self._store.save()
        self.transport.sel_instrument.set_value(inst)
        self.player.instrument_id = inst
        self.player.soundfont_path = self._store.config.soundfont_path
        self.instrument_changed.emit(inst)
        self._mutate_doc(resynth=True)

    def _on_meter_requantize(self, _val: object = None) -> None:
        if not self._syncing and self._raw_notes and (doc := self.score_view.document) is not None:
            rebuilt = studio_io.requantize_from_raw(doc, self._raw_notes, self.toolbar.sel_meter.current_value())
            self._apply_document(rebuilt)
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
        studio_wiring.retranscribe_studio_current(self)

    def _prompt_import_media(self) -> None:
        flt = "Media & Projects (*.mp3 *.wav *.flac *.ogg *.m4a *.mp4 *.mkv *.mid *.midi *.json)"
        if path := AppFileDialog.open_file(self, "dialog.open_media", flt):
            self.open_file_path(path)

    def _save_project(self) -> None:
        if saved := studio_io.save_or_create_bound_project(self, self._store, self._active_project_file, self.score_view.document, self._raw_notes, self._stem_candidates):
            self._active_project_file = saved
            self._refresh_status_banner()
            self.project_saved.emit()

    def _toggle_play(self) -> None:
        self.player.pause() if self.player.is_playing else self.player.play()
        self.transport.set_playing_state(self.player.is_playing)

    def _stop_play(self) -> None:
        self.player.stop()
        self.transport.set_playing_state(False)
        self.score_view.set_playhead_time(self.player.current_time_sec, visible=False)
        self.waveform.set_playhead_sec(self.player.current_time_sec)

    def _on_playback_tick(self) -> None:
        cur, dur, on = self.player.current_time_sec, self.player.duration_sec, self.player.is_playing
        self.transport.set_playing_state(on)
        self.transport.update_position(cur, dur)
        if on:
            self.waveform.set_playhead_sec(cur)
            self.score_view.set_playhead_time(cur, visible=True)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if not self.inspector.edit_lyric.hasFocus() and not self.toolbar.spin_bpm.hasFocus():
            self.score_view.keyPressEvent(event)
            if event.isAccepted():
                return
        super().keyPressEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        if (urls := event.mimeData().urls()) and (local := urls[0].toLocalFile()):
            self.open_file_path(local)

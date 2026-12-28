"""Signal wiring, toolbar/player sync, worker runners, and AB-loop helpers for StudioPage."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from reedear.audio.synth import synthesize_score_audio
from reedear.i18n import tr
from reedear.models.raw import TranscribeOptions
from reedear.models.score import ScoreDocument
from reedear.theory.demo_catalog import DEMO_IDS, build_demo_by_id
from reedear.theory.harmonica_range import diagnose_and_mark_range
from reedear.theory.key_detector import refresh_score_pitches
from reedear.ui.pages.studio_io import (
    open_bulk_lyrics_dialog,
    open_header_meta_dialog,
    open_shortcuts_dialog,
    persist_active_or_draft,
    prompt_export_format,
    resolve_project_media_path,
)
from reedear.ui.pages.studio_voices import switch_whole_score_voice, sync_studio_voice_selectors
from reedear.ui.widgets import AppToast
from reedear.ui.workers import TranscribeWorker, TranscriptionJobOutput

if TYPE_CHECKING:
    from reedear.ui.pages.studio_page import StudioPage

_DEMO_KEYS = {
    "childhood": "score.demo_title",
    "vocal_pop": "score.demo_pop_title",
    "anime_waltz": "score.demo_waltz_title",
}


def sync_player_tracks(
    page: StudioPage,
    doc: ScoreDocument,
    orig: np.ndarray | None,
    synth: np.ndarray,
) -> None:
    """Reset AB loop, configure metronome grid, load audio tracks, and render waveform."""
    page.player.instrument_id = page._store.config.midi_instrument
    page.player.soundfont_path = page._store.config.soundfont_path
    page.player.harmonica_preset = doc.harmonica_preset
    page.player.set_ab_loop(None)
    page.transport.set_ab_loop_badge(False)
    page.player.configure_metronome_grid(
        doc.bpm, doc.beats_per_bar, doc.beat_unit, doc.first_downbeat_sec
    )
    page.player.set_tracks(orig, synth)
    page.waveform.set_audio_waveform(
        orig if orig is not None else synth, 44100, doc.first_downbeat_sec
    )


def apply_doc_to_studio_views(
    page: StudioPage,
    doc: ScoreDocument,
    stem_names: list[str],
) -> None:
    """Sync StudioToolbar controls, NoteInspectorBar, and JianpuScoreView from ScoreDocument."""
    page._syncing = True
    page.toolbar.sel_key.set_value(doc.key_signature)
    page.toolbar.sel_meter.set_value(f"{doc.beats_per_bar}/{doc.beat_unit}")
    page.toolbar.spin_bpm.setValue(doc.bpm)
    page.toolbar.sel_harmonica.set_value(doc.harmonica_preset)
    page.toolbar.sel_notation.set_value(doc.notation_mode)
    page.toolbar.btn_slide.setChecked(doc.show_chromatic_slide)
    page._syncing = False
    page.inspector.update_range_diagnosis(diagnose_and_mark_range(doc))
    sync_studio_voice_selectors(page)
    page.score_view.set_document(doc)


def cycle_studio_demo(page: StudioPage, show_toast: bool = False) -> None:
    """Load the next built-in showcase score into StudioPage without binding a project."""
    page.player.stop()
    page._active_project_file = None
    page._demo_idx = (page._demo_idx + 1) % len(DEMO_IDS)
    demo_id = DEMO_IDS[page._demo_idx]
    doc = build_demo_by_id(demo_id, title_override=tr(_DEMO_KEYS[demo_id]))
    doc.harmonica_preset = page.toolbar.sel_harmonica.current_value() or "chromatic_12"
    doc.notation_mode = page.toolbar.sel_notation.current_value() or "movable_do"
    refresh_score_pitches(doc)
    page._orig_audio, page._raw_notes, page._stem_candidates = None, [], {}
    synth = synthesize_score_audio(
        doc,
        sr=44100,
        soundfont_path=page._store.config.soundfont_path,
        instrument_id=page._store.config.midi_instrument,
    )
    sync_player_tracks(page, doc, None, synth)
    page._apply_document(doc)
    page._refresh_status_banner()
    if show_toast:
        AppToast.info(
            page,
            tr("toast.demo_switched", idx=page._demo_idx + 1, total=len(DEMO_IDS), title=doc.title),
        )


def retranscribe_studio_current(page: StudioPage) -> None:
    """Resolve active media and re-run transcription using currently selected model."""
    media = resolve_project_media_path(
        page._current_media_path, page.score_view.document, page._active_project_file
    )
    if not media:
        AppToast.warning(page, tr("toast.no_retranscribe_media"))
        return
    page._current_media_path = media
    launch_studio_transcription(page, media)


def launch_studio_transcription(page: StudioPage, media_path: str) -> None:
    """Start background TranscribeWorker using currently selected model and report model name."""
    if page._worker is not None and page._worker.isRunning():
        return
    page.player.stop()
    cfg = page._store.config
    chosen_engine = page.toolbar.sel_engine.current_value() or cfg.default_engine
    cfg.default_engine = chosen_engine  # type: ignore[assignment]
    page._store.save()
    model_label = page.current_model_label()
    opts = TranscribeOptions(
        engine_id=chosen_engine,
        time_signature=page.toolbar.sel_meter.current_value() or "4/4",
        extract_lyrics=cfg.extract_lyrics,
    )
    page.progress_bar.setValue(2)
    page.progress_bar.setVisible(True)
    page.btn_cancel.setVisible(True)
    page.lbl_status.set_text_key("toast.transcribing", model=model_label, msg="...", pct=2)
    worker = TranscribeWorker(
        media_path,
        opts,
        cfg.resolved_models_dir(),
        page.toolbar.sel_notation.current_value() or cfg.notation_mode,
        page.toolbar.sel_harmonica.current_value() or cfg.default_harmonica,
        cfg.auto_fold_octaves,
        cfg.soundfont_path,
        cfg.midi_instrument,
    )
    page._worker = worker
    worker.progress.connect(
        lambda p, m, ml=model_label: (
            page.progress_bar.setValue(p),
            page.lbl_status.set_text_key("toast.transcribing", model=ml, msg=m, pct=p),
        )
    )
    worker.finished_ok.connect(lambda out, ml=model_label: finish_studio_transcription(page, out, ml))
    worker.cancelled.connect(lambda: page._end_worker_with_toast("toast.transcribe_cancelled"))
    worker.failed.connect(lambda e: page._end_worker_with_toast("toast.transcribe_error", err=e))
    worker.start()


def finish_studio_transcription(
    page: StudioPage,
    out: TranscriptionJobOutput,
    model_label: str = "",
) -> None:
    """Apply completed transcription output onto StudioPage and auto-save active project."""
    page.progress_bar.setVisible(False)
    page.btn_cancel.setVisible(False)
    cur_doc = page.score_view.document
    if (
        page._active_project_file is not None
        and cur_doc is not None
        and cur_doc.title
        and cur_doc.title != tr("score.untitled")
    ):
        out.score.title = cur_doc.title
    page._orig_audio, page._raw_notes = out.orig_audio, out.raw_result.notes
    page._stem_candidates = out.raw_result.stem_candidates
    sync_player_tracks(page, out.score, out.orig_audio, out.synth_audio)
    page._apply_document(out.score)
    persist_active_or_draft(
        page._store, page._active_project_file, out.score, page._raw_notes, page._stem_candidates
    )
    page.project_saved.emit()
    page._refresh_status_banner()
    used_model = model_label or page.current_model_label()
    AppToast.success(
        page, tr("toast.transcribe_done", model=used_model, measures=len(out.score.measures))
    )


def wire_studio_toolbar(page: StudioPage) -> None:
    """Connect StudioToolbar actions and musical parameter controls to StudioPage."""
    tb = page.toolbar
    tb.back_library_clicked.connect(page.back_to_library_requested.emit)
    tb.import_clicked.connect(page._prompt_import_media)
    tb.demo_clicked.connect(lambda: page.load_demo(show_toast=True))
    tb.retranscribe_clicked.connect(page._retranscribe_current)
    tb.auto_range_clicked.connect(page._apply_auto_range)
    tb.save_project_clicked.connect(page._save_project)
    tb.edit_meta_clicked.connect(lambda: open_header_meta_dialog(page, page.score_view))
    tb.shortcuts_clicked.connect(lambda: open_shortcuts_dialog(page))
    tb.export_format_requested.connect(
        lambda fmt: prompt_export_format(
            page,
            page.score_view.document,
            fmt,
            page.active_project_file,
            page._store.config.midi_instrument,
        )
    )
    tb.undo_clicked.connect(page.score_view.undo_stack.undo)
    tb.redo_clicked.connect(page.score_view.undo_stack.redo)
    tb.zoom_in_clicked.connect(lambda: page.score_view.zoom_by(1.15))
    tb.zoom_out_clicked.connect(lambda: page.score_view.zoom_by(1.0 / 1.15))
    tb.zoom_reset_clicked.connect(page.score_view.reset_zoom)
    tb.engine_changed.connect(page._on_engine_changed)
    tb.voice_changed.connect(lambda v: switch_whole_score_voice(page, v))
    tb.harmonica_changed.connect(lambda p: page._mutate_doc(harmonica=p))
    tb.notation_changed.connect(lambda m: page._mutate_doc(notation=m))
    tb.key_changed.connect(lambda k: page._mutate_doc(key_sig=k))
    tb.bpm_changed.connect(lambda b: page._mutate_doc(bpm=b, resynth=True))
    tb.meter_changed.connect(page._on_meter_requantize)
    tb.transpose_requested.connect(lambda d: page._mutate_doc(transpose=d, resynth=True))
    tb.slide_marks_toggled.connect(lambda on: page._mutate_doc(slide_marks=on))


def wire_studio_canvas_and_transport(page: StudioPage) -> None:
    """Connect WaveformBar, JianpuScoreView, NoteInspectorBar, and TransportBar to StudioPage."""
    page.waveform.beat1_offset_changed.connect(page._on_beat1_changed)
    page.waveform.seek_requested.connect(page.player.seek)
    sv = page.score_view
    sv.selection_changed.connect(page.inspector.update_selection)
    sv.note_audition_requested.connect(
        lambda pitch: (
            page.player.preview_note(pitch)
            if page.isVisible() and page.window().isActiveWindow() and not page.player.is_playing
            else None
        )
    )
    sv.note_time_clicked.connect(page._on_note_time_clicked)
    sv.header_edit_requested.connect(lambda: open_header_meta_dialog(page, sv))
    sv.play_toggle_requested.connect(page._toggle_play)
    sv.ab_loop_toggle_requested.connect(
        lambda: apply_ab_loop_state(page, not page.transport.btn_ab.isChecked())
    )
    sv.score_modified.connect(page._on_score_edited)

    ins = page.inspector
    ins.degree_clicked.connect(lambda deg: (sv.set_selected_degree(deg), sv.setFocus()))
    ins.pitch_shift_clicked.connect(lambda d: (sv.shift_selected_pitch(d), sv.setFocus()))
    ins.rest_clicked.connect(lambda: (sv.set_selected_rest(), sv.setFocus()))
    ins.split_clicked.connect(lambda: (sv.split_selected_note(), sv.setFocus()))
    ins.merge_clicked.connect(lambda: (sv.merge_selected_note(), sv.setFocus()))
    ins.tie_clicked.connect(lambda: (sv.toggle_selected_tie(), sv.setFocus()))
    ins.lyric_submitted.connect(lambda txt: (sv.update_selected_lyric(txt), sv.setFocus()))
    ins.bulk_lyrics_clicked.connect(lambda: open_bulk_lyrics_dialog(page, sv))
    ins.stem_switch_requested.connect(page._on_stem_switch)

    tr_bar = page.transport
    tr_bar.play_toggled.connect(page._toggle_play)
    tr_bar.stop_clicked.connect(page._stop_play)
    tr_bar.seek_changed.connect(page.player.seek)
    tr_bar.ab_loop_toggled.connect(lambda active: apply_ab_loop_state(page, active))
    tr_bar.metronome_toggled.connect(lambda on: setattr(page.player, "metronome_enabled", on))
    tr_bar.orig_volume_changed.connect(lambda v: setattr(page.player, "orig_volume", v))
    tr_bar.instrument_changed.connect(page.set_midi_instrument)
    tr_bar.synth_volume_changed.connect(lambda v: setattr(page.player, "synth_volume", v))
    tr_bar.speed_changed.connect(lambda s: setattr(page.player, "speed", s))


def apply_ab_loop_state(page: StudioPage, active: bool) -> None:
    """Enable or clear AB section loop around currently selected measures."""
    doc = page.score_view.document
    m_idxs = sorted(page.score_view.selected_measure_indices())
    if not active or doc is None or not m_idxs:
        page.player.set_ab_loop(None)
        page.score_view.set_loop_measure_range(None)
        page.transport.set_ab_loop_badge(False)
        if active and not m_idxs:
            AppToast.info(page, tr("toast.ab_loop_hint"))
        return
    b0, b1 = m_idxs[0], m_idxs[-1]
    t_a = doc.tick_to_seconds(b0, 0.0)
    t_b = doc.tick_to_seconds(b1 + 1, 0.0)
    page.player.set_ab_loop((t_a, t_b))
    page.score_view.set_loop_measure_range((b0, b1))
    page.transport.set_ab_loop_badge(True, b0 + 1, b1 + 1)

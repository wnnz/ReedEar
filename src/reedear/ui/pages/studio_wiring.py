"""Signal wiring and AB-loop helper functions keeping StudioPage clean and modular."""

from __future__ import annotations

from typing import TYPE_CHECKING

from reedear.i18n import tr
from reedear.ui.pages.studio_io import (
    open_bulk_lyrics_dialog,
    open_header_meta_dialog,
    open_shortcuts_dialog,
    prompt_export_format,
)
from reedear.ui.widgets import AppToast

if TYPE_CHECKING:
    from reedear.ui.pages.studio_page import StudioPage


def wire_studio_toolbar(page: StudioPage) -> None:
    """Connect StudioToolbar actions and musical parameter controls to StudioPage."""
    tb = page.toolbar
    tb.import_clicked.connect(page._prompt_import_media)
    tb.demo_clicked.connect(lambda: page.load_demo(show_toast=True))
    tb.retranscribe_clicked.connect(page._retranscribe_current)
    tb.auto_range_clicked.connect(page._apply_auto_range)
    tb.save_project_clicked.connect(page._save_project)
    tb.edit_meta_clicked.connect(lambda: open_header_meta_dialog(page, page.score_view))
    tb.shortcuts_clicked.connect(lambda: open_shortcuts_dialog(page))
    for fmt, sig in (
        ("pdf", tb.export_pdf_clicked),
        ("svg", tb.export_svg_clicked),
        ("png", tb.export_png_clicked),
        ("midi", tb.export_midi_clicked),
        ("xml", tb.export_xml_clicked),
    ):
        sig.connect(lambda f=fmt: prompt_export_format(page, page.score_view.document, f))
    tb.undo_clicked.connect(page.score_view.undo_stack.undo)
    tb.redo_clicked.connect(page.score_view.undo_stack.redo)
    tb.zoom_in_clicked.connect(lambda: page.score_view.zoom_by(1.15))
    tb.zoom_out_clicked.connect(lambda: page.score_view.zoom_by(1.0 / 1.15))
    tb.zoom_reset_clicked.connect(page.score_view.reset_zoom)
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
    sv.note_audition_requested.connect(page.player.preview_note)
    sv.note_time_clicked.connect(page._on_note_time_clicked)
    sv.header_edit_requested.connect(lambda: open_header_meta_dialog(page, sv))
    sv.play_toggle_requested.connect(page._toggle_play)
    sv.ab_loop_toggle_requested.connect(
        lambda: apply_ab_loop_state(page, not page.transport.btn_ab.isChecked())
    )
    sv.score_modified.connect(page._on_score_edited)

    ins = page.inspector
    ins.pitch_shift_clicked.connect(sv.shift_selected_pitch)
    ins.rest_clicked.connect(sv.set_selected_rest)
    ins.split_clicked.connect(sv.split_selected_note)
    ins.merge_clicked.connect(sv.merge_selected_note)
    ins.tie_clicked.connect(sv.toggle_selected_tie)
    ins.lyric_submitted.connect(sv.update_selected_lyric)
    ins.bulk_lyrics_clicked.connect(lambda: open_bulk_lyrics_dialog(page, sv))
    ins.stem_switch_requested.connect(page._on_stem_switch)

    tr_bar = page.transport
    tr_bar.play_toggled.connect(page._toggle_play)
    tr_bar.stop_clicked.connect(page._stop_play)
    tr_bar.seek_changed.connect(page.player.seek)
    tr_bar.ab_loop_toggled.connect(lambda active: apply_ab_loop_state(page, active))
    tr_bar.metronome_toggled.connect(lambda on: setattr(page.player, "metronome_enabled", on))
    tr_bar.orig_volume_changed.connect(lambda v: setattr(page.player, "orig_volume", v))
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

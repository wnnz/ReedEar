"""Voice/melody track option formatting and zero-wait whole-score voice switching for StudioPage."""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING

from reedear.i18n import tr
from reedear.models.raw import RawNoteEvent
from reedear.theory.harmonica_range import adapt_score_to_harmonica
from reedear.ui.canvas.undo_advanced import DocMutationCommand
from reedear.ui.pages import studio_io
from reedear.ui.widgets import AppToast

if TYPE_CHECKING:
    from reedear.ui.pages.studio_page import StudioPage

_VOICE_PRIORITY: tuple[str, ...] = (
    "lead_pure",
    "vocals",
    "piano",
    "violin",
    "guitar",
    "instrumental",
    "piano_full",
    "sub_melody",
    "duet_blend",
    "main",
)

_VOICE_I18N_KEYS: dict[str, str] = {
    "lead_pure": "studio.voice.lead_pure",
    "main": "studio.voice.lead_pure",
    "piano": "studio.voice.piano",
    "piano_full": "studio.voice.piano_full",
    "violin": "studio.voice.violin",
    "guitar": "studio.voice.guitar",
    "vocals": "studio.voice.vocals",
    "instrumental": "studio.voice.instrumental",
    "sub_melody": "studio.voice.sub_melody",
    "duet_blend": "studio.voice.duet_blend",
}


def format_voice_label(voice_id: str) -> str:
    """Return localized human-readable label for a canonical voice ID or MIDI track name."""
    if key := _VOICE_I18N_KEYS.get(voice_id):
        return tr(key)
    return voice_id


def format_voice_options(
    stem_candidates: dict[str, list[RawNoteEvent]],
) -> list[tuple[str, str]]:
    """Build ordered (voice_id, localized_label) tuples for non-empty candidate tracks."""
    non_empty = {k: v for k, v in stem_candidates.items() if v}
    ordered_ids: list[str] = [k for k in _VOICE_PRIORITY if k in non_empty]
    for extra in sorted(non_empty.keys()):
        if extra not in ordered_ids:
            ordered_ids.append(extra)
    return [(vid, format_voice_label(vid)) for vid in ordered_ids]


def infer_active_voice_id(
    raw_notes: list[RawNoteEvent],
    stem_candidates: dict[str, list[RawNoteEvent]],
) -> str:
    """Identify which candidate track currently backs `raw_notes`."""
    if not stem_candidates:
        return ""
    if raw_notes:
        sig = (len(raw_notes), raw_notes[0].pitch_midi, round(raw_notes[0].onset_sec, 2))
        for vid, cand in stem_candidates.items():
            if cand and (len(cand), cand[0].pitch_midi, round(cand[0].onset_sec, 2)) == sig:
                return vid
    if "lead_pure" in stem_candidates:
        return "lead_pure"
    opts = format_voice_options(stem_candidates)
    return opts[0][0] if opts else ""


def sync_studio_voice_selectors(page: StudioPage) -> None:
    """Refresh top whole-score voice selector and bottom per-bar voice selector."""
    opts = format_voice_options(page._stem_candidates)
    active_id = infer_active_voice_id(page._raw_notes, page._stem_candidates)
    was_sync = page._syncing
    page._syncing = True
    try:
        page.toolbar.set_available_voices(opts, active_id)
        page.inspector.set_available_stems(opts)
    finally:
        page._syncing = was_sync


def switch_whole_score_voice(page: StudioPage, voice_id: str) -> None:
    """Instantly re-quantize the entire score from a cached candidate voice with Undo support."""
    if page._syncing or not voice_id or (doc := page.score_view.document) is None:
        return
    cand_notes = page._stem_candidates.get(voice_id)
    if not cand_notes:
        return
    page._raw_notes = list(cand_notes)
    meter_str = f"{doc.beats_per_bar}/{doc.beat_unit}"
    rebuilt = studio_io.requantize_from_raw(doc, page._raw_notes, meter_str)
    if page._store.config.auto_fold_octaves:
        adapt_score_to_harmonica(rebuilt, rebuilt.harmonica_preset)

    new_measures = copy.deepcopy(rebuilt.measures)
    page.score_view.undo_stack.push(
        DocMutationCommand(
            f"Switch Voice: {voice_id}",
            doc,
            lambda d: setattr(d, "measures", copy.deepcopy(new_measures)),
            page.score_view._on_edit_applied,
        )
    )
    AppToast.info(page, tr("toast.voice_switched", voice=format_voice_label(voice_id)))

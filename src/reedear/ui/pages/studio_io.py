"""Studio file I/O, active song project auto-save, modal dialogs, and multi-format export."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

import numpy as np
from PySide6.QtWidgets import QWidget

from reedear.audio.instruments import DEFAULT_INSTRUMENT_ID
from reedear.audio.loader import load_audio_file
from reedear.audio.synth import export_score_to_midi
from reedear.config import ConfigStore
from reedear.engines.beat_tracker import parse_time_signature
from reedear.i18n import tr
from reedear.models.project import load_project_file, save_project_file
from reedear.models.raw import BeatGrid, RawNoteEvent
from reedear.models.score import ScoreDocument
from reedear.models.workspace import PROJECT_FILENAME, create_song_project
from reedear.theory.harmonica_range import transpose_score
from reedear.theory.key_detector import refresh_score_pitches
from reedear.theory.quantizer import quantize_to_score
from reedear.ui.canvas import JianpuScoreView
from reedear.ui.exporter import (
    export_score_musicxml,
    export_score_pdf,
    export_score_png,
    export_score_svg,
)
from reedear.ui.widgets import (
    AppFileDialog,
    AppHeaderMetaDialog,
    AppLyricsDialog,
    AppShortcutsDialog,
    AppToast,
)

logger = logging.getLogger(__name__)


def apply_doc_mutation(
    doc: ScoreDocument,
    harmonica: str = "",
    notation: str = "",
    key_sig: str = "",
    bpm: float = 0.0,
    transpose: int = 0,
    slide_marks: bool | None = None,
) -> None:
    """Mutate musical metadata on ScoreDocument and refresh Jianpu degrees in place."""
    if harmonica:
        doc.harmonica_preset = harmonica
    if notation:
        doc.notation_mode = notation
    if key_sig:
        doc.key_signature = key_sig
    if bpm > 0.0:
        doc.bpm = bpm
    if slide_marks is not None:
        doc.show_chromatic_slide = slide_marks
    if transpose != 0:
        transpose_score(doc, transpose)
    else:
        refresh_score_pitches(doc)


def requantize_from_raw(
    doc: ScoreDocument,
    raw_notes: list[RawNoteEvent],
    meter_str: str,
) -> ScoreDocument:
    """Re-quantize cached raw notes when meter or Beat-1 offset changes."""
    num, den = parse_time_signature(meter_str or "4/4")
    grid = BeatGrid(doc.bpm, num, den, doc.first_downbeat_sec)
    rebuilt = quantize_to_score(
        raw_notes,
        grid,
        doc.title,
        doc.key_signature,
        doc.notation_mode,
        doc.harmonica_preset,
        doc.audio_path,
    )
    rebuilt.credit = doc.credit
    rebuilt.show_chromatic_slide = doc.show_chromatic_slide
    return rebuilt


def resolve_project_media_path(
    current_media: str,
    doc: ScoreDocument | None,
    active_project_file: Path | None,
) -> str:
    """Resolve active source audio/MIDI file from memory, ScoreDocument, or <project>/media/."""
    for candidate in (current_media, doc.audio_path if doc is not None else ""):
        if candidate and Path(candidate).is_file():
            return str(Path(candidate).resolve())
    if active_project_file is not None:
        media_dir = active_project_file.parent / "media"
        if media_dir.is_dir():
            for child in sorted(media_dir.iterdir()):
                if child.is_file():
                    return str(child.resolve())
    return ""


def load_saved_project_bundle(
    file_path: Path,
) -> tuple[ScoreDocument, list[RawNoteEvent], dict[str, list[RawNoteEvent]], np.ndarray | None]:
    """Load .reedear.json project along with its referenced original audio if still present."""
    doc, raw_notes, stems = load_project_file(file_path)
    resolved_media = resolve_project_media_path("", doc, file_path)
    if resolved_media:
        doc.audio_path = resolved_media
    orig_audio: np.ndarray | None = None
    if resolved_media:
        try:
            orig_audio, _ = load_audio_file(resolved_media, 44100)
        except (OSError, RuntimeError, ValueError):
            orig_audio = None
    return doc, raw_notes, stems, orig_audio


def stage_media_into_project(
    store: ConfigStore,
    active_project_file: Path | None,
    media_path: str,
    harmonica_preset: str,
    notation_mode: str,
) -> tuple[Path, str]:
    """Bind or copy imported media into an active song project folder (creating one if unbound)."""
    src = Path(media_path)
    if active_project_file is not None and active_project_file.exists():
        if active_project_file.name == PROJECT_FILENAME:
            media_dir = active_project_file.parent / "media"
            media_dir.mkdir(parents=True, exist_ok=True)
            dst = media_dir / src.name
            if src.exists() and src.resolve() != dst.resolve():
                shutil.copy2(src, dst)
            return active_project_file, str(dst.resolve())
        return active_project_file, str(src.resolve())

    proj_file, managed_media = create_song_project(
        projects_dir=store.config.resolved_projects_dir(),
        title=src.stem or tr("score.untitled"),
        media_source=src,
        harmonica_preset=harmonica_preset,
        notation_mode=notation_mode,
    )
    store.config.add_recent_project(str(proj_file))
    store.save()
    return proj_file, (managed_media or str(src.resolve()))


def persist_active_or_draft(
    store: ConfigStore,
    active_project_file: Path | None,
    doc: ScoreDocument | None,
    raw_notes: list[RawNoteEvent],
    stems: dict[str, list[RawNoteEvent]],
) -> Path | None:
    """Auto-save directly into active song project when bound, or fallback recovery draft."""
    if doc is None:
        return None
    try:
        if active_project_file is not None:
            saved = save_project_file(active_project_file, doc, raw_notes, stems)
            store.config.add_recent_project(str(saved))
            store.save()
            return saved
        draft_path = store.config.resolved_projects_dir() / "_autosave_draft.reedear.json"
        return save_project_file(draft_path, doc, raw_notes, stems)
    except OSError as exc:
        logger.debug("Project auto-save skipped: %s", exc)
        return None


def save_or_create_bound_project(
    parent: QWidget,
    store: ConfigStore,
    active_project_file: Path | None,
    doc: ScoreDocument | None,
    raw_notes: list[RawNoteEvent],
    stems: dict[str, list[RawNoteEvent]],
) -> Path | None:
    """Save into active project folder immediately, or promote an unbound score into a project."""
    if doc is None:
        return None
    target = active_project_file
    if target is None:
        target, _ = create_song_project(
            projects_dir=store.config.resolved_projects_dir(),
            title=doc.title or tr("score.untitled"),
            initial_doc=doc,
            harmonica_preset=doc.harmonica_preset,
            notation_mode=doc.notation_mode,
        )
    saved = save_project_file(target, doc, raw_notes, stems)
    store.config.add_recent_project(str(saved))
    store.save()
    AppToast.success(parent, tr("toast.save_ok", path=str(saved.parent if saved.name == PROJECT_FILENAME else saved)))
    return saved.resolve()


def prompt_export_format(
    parent: QWidget,
    doc: ScoreDocument | None,
    fmt: str,
    active_project_file: Path | None = None,
    instrument_id: str = DEFAULT_INSTRUMENT_ID,
) -> None:
    """Prompt file save dialog (defaulting to <project>/exports/) and export ScoreDocument."""
    if doc is None:
        return
    base_dir = Path.cwd()
    if active_project_file is not None:
        exp_dir = active_project_file.parent / "exports"
        exp_dir.mkdir(parents=True, exist_ok=True)
        base_dir = exp_dir
    specs = {
        "pdf": ("dialog.export_pdf", f"{doc.title}.pdf", "PDF (*.pdf)", export_score_pdf),
        "svg": ("dialog.export_svg", f"{doc.title}.svg", "SVG (*.svg)", export_score_svg),
        "png": ("dialog.export_png", f"{doc.title}.png", "PNG (*.png)", export_score_png),
        "midi": (
            "dialog.export_midi",
            f"{doc.title}.mid",
            "MIDI (*.mid)",
            lambda d, p: export_score_to_midi(d, p, instrument_id=instrument_id),
        ),
        "xml": (
            "dialog.export_xml",
            f"{doc.title}.musicxml",
            "MusicXML (*.musicxml *.xml)",
            export_score_musicxml,
        ),
    }
    if entry := specs.get(fmt):
        title_key, default_name, flt, fn = entry
        default_path = str(base_dir / default_name)
        if path := AppFileDialog.save_file(parent, title_key, default_path, flt):
            AppToast.success(parent, tr("toast.export_ok", path=str(fn(doc, path))))


def open_bulk_lyrics_dialog(parent: QWidget, score_view: JianpuScoreView) -> None:
    dlg = AppLyricsDialog(parent.window())
    if dlg.exec():
        filled = score_view.apply_bulk_lyrics(dlg.lyrics_text())
        AppToast.success(parent, tr("toast.lyrics_filled", count=filled))


def open_header_meta_dialog(parent: QWidget, score_view: JianpuScoreView) -> None:
    if (doc := score_view.document) is None:
        return
    dlg = AppHeaderMetaDialog(doc.title, doc.credit, parent.window())
    if dlg.exec():
        score_view.update_header_meta(dlg.edit_title.text(), dlg.edit_credit.text())


def open_shortcuts_dialog(parent: QWidget) -> None:
    AppShortcutsDialog(parent.window()).exec()

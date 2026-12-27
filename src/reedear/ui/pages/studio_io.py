"""Studio file I/O, score mutation, and export helpers keeping studio_page.py concise."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtWidgets import QWidget

from reedear.audio.loader import load_audio_file
from reedear.audio.synth import export_score_to_midi
from reedear.config import ConfigStore
from reedear.engines.beat_tracker import parse_time_signature
from reedear.i18n import tr
from reedear.models.project import load_project_file, save_project_file
from reedear.models.raw import BeatGrid, RawNoteEvent
from reedear.models.score import ScoreDocument
from reedear.theory.harmonica_range import transpose_score
from reedear.theory.key_detector import refresh_score_pitches
from reedear.theory.quantizer import quantize_to_score
from reedear.ui.exporter import export_score_pdf, export_score_png, export_score_svg
from reedear.ui.widgets import AppFileDialog, AppToast


def apply_doc_mutation(
    doc: ScoreDocument,
    harmonica: str = "",
    notation: str = "",
    key_sig: str = "",
    bpm: float = 0.0,
    transpose: int = 0,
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
    return quantize_to_score(
        raw_notes,
        grid,
        doc.title,
        doc.key_signature,
        doc.notation_mode,
        doc.harmonica_preset,
        doc.audio_path,
    )


def load_saved_project_bundle(
    file_path: Path,
) -> tuple[ScoreDocument, list[RawNoteEvent], dict[str, list[RawNoteEvent]], np.ndarray | None]:
    """Load .reedear.json project along with its referenced original audio if still present."""
    doc, raw_notes, stems = load_project_file(file_path)
    orig_audio: np.ndarray | None = None
    if doc.audio_path and Path(doc.audio_path).exists():
        try:
            orig_audio, _ = load_audio_file(doc.audio_path, 44100)
        except (OSError, RuntimeError, ValueError):
            orig_audio = None
    return doc, raw_notes, stems, orig_audio


def prompt_and_save_project(
    parent: QWidget,
    store: ConfigStore,
    doc: ScoreDocument | None,
    raw_notes: list[RawNoteEvent],
    stems: dict[str, list[RawNoteEvent]],
) -> bool:
    """Open save dialog, persist .reedear.json, update recent projects, and toast."""
    if doc is None:
        return False
    default = str(store.config.resolved_projects_dir() / f"{doc.title}.reedear.json")
    path = AppFileDialog.save_file(
        parent,
        "dialog.save_project",
        default,
        "ReedEar (*.reedear.json *.json)",
    )
    if not path:
        return False
    saved = save_project_file(path, doc, raw_notes, stems)
    store.config.add_recent_project(str(saved))
    store.save()
    AppToast.success(parent, tr("toast.save_ok", path=str(saved)))
    return True


def prompt_export_format(
    parent: QWidget,
    doc: ScoreDocument | None,
    fmt: str,
) -> None:
    """Prompt file save dialog and export ScoreDocument to pdf, svg, png, or midi."""
    if doc is None:
        return
    if fmt == "pdf":
        p = AppFileDialog.save_file(parent, "dialog.export_pdf", f"{doc.title}.pdf", "PDF (*.pdf)")
        if p:
            AppToast.success(parent, tr("toast.export_ok", path=str(export_score_pdf(doc, p))))
    elif fmt == "svg":
        p = AppFileDialog.save_file(parent, "dialog.export_svg", f"{doc.title}.svg", "SVG (*.svg)")
        if p:
            AppToast.success(parent, tr("toast.export_ok", path=str(export_score_svg(doc, p))))
    elif fmt == "png":
        p = AppFileDialog.save_file(parent, "dialog.export_png", f"{doc.title}.png", "PNG (*.png)")
        if p:
            AppToast.success(parent, tr("toast.export_ok", path=str(export_score_png(doc, p))))
    elif fmt == "midi":
        p = AppFileDialog.save_file(parent, "dialog.export_midi", f"{doc.title}.mid", "MIDI (*.mid)")
        if p:
            AppToast.success(parent, tr("toast.export_ok", path=str(export_score_to_midi(doc, p))))

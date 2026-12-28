"""JSON serialization and deserialization for .reedear.json score project bundles."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from reedear.models.raw import RawNoteEvent
from reedear.models.score import Measure, ScoreDocument, ScoreNote

PROJECT_FORMAT_VERSION = 1


def _raw_note_from_dict(data: dict[str, Any]) -> RawNoteEvent:
    return RawNoteEvent(
        pitch_midi=int(data["pitch_midi"]),
        onset_sec=float(data["onset_sec"]),
        offset_sec=float(data["offset_sec"]),
        velocity=int(data.get("velocity", 90)),
        confidence=float(data.get("confidence", 1.0)),
        source_stem=str(data.get("source_stem", "main")),
        lyric=str(data.get("lyric", "")),
    )


def _score_note_from_dict(data: dict[str, Any]) -> ScoreNote:
    pitch_val = data.get("midi_pitch")
    kwargs: dict[str, Any] = {
        "midi_pitch": None if pitch_val is None else int(pitch_val),
        "degree": int(data.get("degree", 0)),
        "accidental": str(data.get("accidental", "")),
        "octave_shift": int(data.get("octave_shift", 0)),
        "start_tick": int(data.get("start_tick", 0)),
        "duration_ticks": int(data.get("duration_ticks", 12)),
        "tied_from_prev": bool(data.get("tied_from_prev", False)),
        "tied_to_next": bool(data.get("tied_to_next", False)),
        "is_triplet": bool(data.get("is_triplet", False)),
        "out_of_range": bool(data.get("out_of_range", False)),
        "lyric": str(data.get("lyric", "")),
        "source_stem": str(data.get("source_stem", "main")),
    }
    if data.get("note_id"):
        kwargs["note_id"] = str(data["note_id"])
    return ScoreNote(**kwargs)


def _measure_from_dict(data: dict[str, Any], fallback_num: int) -> Measure:
    raw_notes = data.get("notes", [])
    notes: list[ScoreNote] = []
    for raw_n in raw_notes:
        sn = _score_note_from_dict(raw_n)
        if sn.is_rest and sn.duration_ticks >= 24 and sn.duration_ticks % 12 == 0:
            for step in range(sn.duration_ticks // 12):
                notes.append(
                    ScoreNote(
                        midi_pitch=None,
                        degree=0,
                        start_tick=sn.start_tick + step * 12,
                        duration_ticks=12,
                        note_id=(sn.note_id if step == 0 else ScoreNote(None, 0).note_id),
                    )
                )
        else:
            notes.append(sn)
    return Measure(
        number=int(data.get("number", fallback_num)),
        total_ticks=int(data.get("total_ticks", 48)),
        key_change=data.get("key_change"),
        notes=notes,
    )


def _score_doc_from_dict(data: dict[str, Any]) -> ScoreDocument:
    measures_raw = data.get("measures", [])
    measures = [_measure_from_dict(m, idx + 1) for idx, m in enumerate(measures_raw)]
    return ScoreDocument(
        title=str(data.get("title", "未命名曲谱")),
        credit=str(data.get("credit", "")),
        key_signature=str(data.get("key_signature", "C")),
        notation_mode=str(data.get("notation_mode", "movable_do")),
        beats_per_bar=int(data.get("beats_per_bar", 4)),
        beat_unit=int(data.get("beat_unit", 4)),
        bpm=float(data.get("bpm", 96.0)),
        first_downbeat_sec=float(data.get("first_downbeat_sec", 0.0)),
        harmonica_preset=str(data.get("harmonica_preset", "chromatic_12")),
        transpose_semitones=int(data.get("transpose_semitones", 0)),
        show_chromatic_slide=bool(data.get("show_chromatic_slide", False)),
        audio_path=str(data.get("audio_path", "")),
        measures=measures,
    )


def save_project_file(
    file_path: str | Path,
    doc: ScoreDocument,
    raw_notes: list[RawNoteEvent] | None = None,
    stem_candidates: dict[str, list[RawNoteEvent]] | None = None,
) -> Path:
    """Persist ScoreDocument and cached raw stem notes to a UTF-8 .reedear.json file."""
    target = Path(file_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": PROJECT_FORMAT_VERSION,
        "score": asdict(doc),
        "raw_notes": [asdict(n) for n in (raw_notes or [])],
        "stem_candidates": {
            stem: [asdict(n) for n in notes]
            for stem, notes in (stem_candidates or {}).items()
        },
    }
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return target


def load_project_file(
    file_path: str | Path,
) -> tuple[ScoreDocument, list[RawNoteEvent], dict[str, list[RawNoteEvent]]]:
    """Load ScoreDocument, raw notes, and stem candidates from a .reedear.json file."""
    source = Path(file_path)
    payload = json.loads(source.read_text(encoding="utf-8"))
    score_dict = payload.get("score", payload)
    doc = _score_doc_from_dict(score_dict)
    raw_notes = [_raw_note_from_dict(n) for n in payload.get("raw_notes", [])]
    stems = {
        str(stem): [_raw_note_from_dict(n) for n in notes]
        for stem, notes in payload.get("stem_candidates", {}).items()
    }
    return doc, raw_notes, stems

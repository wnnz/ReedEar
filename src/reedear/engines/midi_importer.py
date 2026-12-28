"""Zero-AI instant MIDI importer with automatic lead-melody track scoring."""

from __future__ import annotations

from pathlib import Path

import symusic

from reedear.models.raw import (
    BeatGrid,
    RawNoteEvent,
    RawTranscriptionResult,
    TranscribeOptions,
)
from reedear.theory.melody_skyline import extract_skyline_melody


def _track_melody_score(notes: list[RawNoteEvent]) -> float:
    """Rank candidate MIDI tracks by harmonica/vocal register, monophony, and activity."""
    if not notes:
        return -1e9
    pitches = [n.pitch_midi for n in notes]
    median_p = sorted(pitches)[len(pitches) // 2]
    register_score = -abs(median_p - 70) * 1.2
    ordered = sorted(notes, key=lambda n: n.onset_sec)
    overlaps = sum(
        1 for i in range(len(ordered) - 1) if ordered[i + 1].onset_sec < ordered[i].offset_sec - 0.03
    )
    mono_ratio = 1.0 - (overlaps / max(1, len(ordered)))
    activity_bonus = min(25.0, len(ordered) * 0.15)
    return register_score + mono_ratio * 35.0 + activity_bonus


def _extract_track_candidates(
    score_sec: object,
) -> tuple[dict[str, list[RawNoteEvent]], str]:
    stem_candidates: dict[str, list[RawNoteEvent]] = {}
    best_key = ""
    best_score = -1e12
    for idx, track in enumerate(score_sec.tracks):  # type: ignore[attr-defined]
        if track.is_drum or len(track.notes) == 0:
            continue
        stem_key = f"{idx + 1}:{(track.name or f'Track {idx + 1}').strip()}"
        raw_list = [
            RawNoteEvent(
                pitch_midi=int(n.pitch),
                onset_sec=float(n.time),
                offset_sec=float(n.time + max(0.03, n.duration)),
                velocity=int(n.velocity),
                source_stem=stem_key,
            )
            for n in track.notes
        ]
        melody = extract_skyline_melody(raw_list, stem_label=stem_key)
        if not melody:
            continue
        stem_candidates[stem_key] = melody
        sc = _track_melody_score(raw_list)
        if sc > best_score:
            best_score, best_key = sc, stem_key
    return stem_candidates, best_key


def import_midi_file(
    midi_path: str | Path,
    options: TranscribeOptions | None = None,
) -> RawTranscriptionResult:
    """Parse a .mid/.midi file in milliseconds and extract clean lead melody + track stems."""
    path = Path(midi_path)
    score_sec = symusic.Score(str(path), ttype="second")

    bpm = float(score_sec.tempos[0].qpm) if score_sec.tempos else 100.0
    beats_per_bar, beat_unit = 4, 4
    if score_sec.time_signatures:
        ts = score_sec.time_signatures[0]
        if ts.numerator in (2, 3, 4, 6) and ts.denominator in (4, 8):
            beats_per_bar, beat_unit = int(ts.numerator), int(ts.denominator)
    if options and options.bpm_hint:
        bpm = float(options.bpm_hint)

    stem_candidates, best_key = _extract_track_candidates(score_sec)
    chosen = list(stem_candidates.get(best_key, []))
    first_onset = min((n.onset_sec for n in chosen), default=0.0)
    quarter_sec = 60.0 / max(30.0, bpm)
    bar_sec = quarter_sec * (beats_per_bar * 0.5 if beat_unit == 8 else beats_per_bar)
    downbeat = 0.0 if first_onset < bar_sec * 0.95 else int(first_onset // bar_sec) * bar_sec

    grid = BeatGrid(
        bpm=round(bpm, 1),
        beats_per_bar=beats_per_bar,
        beat_unit=beat_unit,
        first_downbeat_sec=round(downbeat, 4),
    )
    return RawTranscriptionResult(
        notes=chosen,
        beat_grid=grid,
        stem_candidates=stem_candidates,
        detected_title=path.stem,
    )

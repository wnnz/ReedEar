"""Score preview synthesizer (multi-instrument physical synth + .sf2 + General MIDI export)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import symusic

from reedear.audio.instruments import (
    DEFAULT_INSTRUMENT_ID,
    get_instrument_spec,
    render_instrument_tone,
)
from reedear.models.score import TICKS_PER_QUARTER, ScoreDocument

_RINGING_INSTRUMENTS = frozenset({"piano", "acoustic_guitar", "music_box"})


def _collect_merged_note_spans(doc: ScoreDocument) -> list[tuple[int, float, float]]:
    """Merge tied ScoreNotes into continuous (midi_pitch, onset_sec, offset_sec) spans."""
    spans: list[tuple[int, float, float]] = []
    active_pitch: int | None = None
    active_start: float = 0.0

    for m_idx, measure in enumerate(doc.measures):
        for note in measure.notes:
            t0 = doc.tick_to_seconds(m_idx, note.start_tick)
            t1 = doc.tick_to_seconds(m_idx, note.end_tick)
            if note.is_rest or note.midi_pitch is None:
                if active_pitch is not None:
                    spans.append((active_pitch, active_start, t0))
                    active_pitch = None
                continue
            if note.tied_from_prev and active_pitch == note.midi_pitch:
                if not note.tied_to_next:
                    spans.append((active_pitch, active_start, t1))
                    active_pitch = None
            else:
                if active_pitch is not None:
                    spans.append((active_pitch, active_start, t0))
                if note.tied_to_next:
                    active_pitch = note.midi_pitch
                    active_start = t0
                else:
                    spans.append((note.midi_pitch, t0, t1))
                    active_pitch = None
    if active_pitch is not None and doc.measures:
        spans.append((active_pitch, active_start, doc.total_duration_sec))
    return spans


def _try_fluidsynth_render(
    spans: list[tuple[int, float, float]],
    total_samples: int,
    sr: int,
    soundfont_path: str,
    gm_program: int = 22,
) -> np.ndarray | None:
    if not soundfont_path or not Path(soundfont_path).exists():
        return None
    try:
        import fluidsynth  # type: ignore[import-not-found]

        fs = fluidsynth.Synth(samplerate=float(sr))
        sfid = fs.sfload(soundfont_path)
        fs.program_select(0, sfid, 0, int(gm_program))
        events: list[tuple[int, bool, int]] = []
        for pitch, t0, t1 in spans:
            s0 = max(0, min(total_samples - 1, int(t0 * sr)))
            s1 = max(s0 + 1, min(total_samples, int(t1 * sr)))
            events.append((s0, True, pitch))
            events.append((s1, False, pitch))
        events.sort(key=lambda e: (e[0], e[1]))

        out = np.zeros((total_samples, 2), dtype=np.float32)
        cursor = 0
        for sample_pos, is_on, pitch in events:
            if sample_pos > cursor:
                chunk = fs.get_samples(sample_pos - cursor)
                out[cursor:sample_pos] = np.asarray(chunk, dtype=np.float32).reshape(-1, 2) / 32768.0
                cursor = sample_pos
            if is_on:
                fs.noteon(0, pitch, 96)
            else:
                fs.noteoff(0, pitch)
        if cursor < total_samples:
            chunk = fs.get_samples(total_samples - cursor)
            out[cursor:] = np.asarray(chunk, dtype=np.float32).reshape(-1, 2) / 32768.0
        fs.delete()
        return out
    except (ImportError, OSError, RuntimeError, ValueError):
        return None


def synthesize_score_audio(
    doc: ScoreDocument,
    sr: int = 44100,
    soundfont_path: str = "",
    min_length_samples: int = 0,
    instrument_id: str = DEFAULT_INSTRUMENT_ID,
) -> np.ndarray:
    """Render ScoreDocument to stereo float32 (N, 2) preview buffer using selected instrument."""
    spec = get_instrument_spec(instrument_id)
    spans = _collect_merged_note_spans(doc)
    total_samples = max(min_length_samples, int((doc.total_duration_sec + 0.35) * sr), 1)

    sf2_audio = _try_fluidsynth_render(spans, total_samples, sr, soundfont_path, spec.gm_program)
    if sf2_audio is not None:
        return sf2_audio

    tail_bonus = 0.14 if spec.instrument_id in _RINGING_INSTRUMENTS else 0.0
    mono = np.zeros(total_samples, dtype=np.float32)
    for pitch, t0, t1 in spans:
        dur = max(0.04, t1 - t0) + tail_bonus
        s0 = max(0, int(t0 * sr))
        tone = render_instrument_tone(
            pitch,
            dur,
            sr=sr,
            instrument_id=spec.instrument_id,
            harmonica_preset=doc.harmonica_preset,
        )
        s1 = min(total_samples, s0 + len(tone))
        if s1 > s0:
            mono[s0:s1] += tone[: s1 - s0]
    np.clip(mono, -0.95, 0.95, out=mono)
    return np.stack([mono, mono], axis=1)


def synthesize_single_note(
    midi_pitch: int,
    dur_sec: float = 0.26,
    sr: int = 44100,
    instrument_id: str = DEFAULT_INSTRUMENT_ID,
    soundfont_path: str = "",
    harmonica_preset: str = "chromatic_12",
) -> np.ndarray:
    """Synthesize a quick single-note audition clip in the active MIDI instrument."""
    spec = get_instrument_spec(instrument_id)
    clip_dur = dur_sec + (0.12 if spec.instrument_id in _RINGING_INSTRUMENTS else 0.0)
    total_samples = max(1, int((clip_dur + 0.04) * sr))
    sf2_audio = _try_fluidsynth_render(
        [(midi_pitch, 0.0, dur_sec)], total_samples, sr, soundfont_path, spec.gm_program
    )
    if sf2_audio is not None:
        return sf2_audio
    tone = render_instrument_tone(
        midi_pitch,
        clip_dur,
        sr=sr,
        instrument_id=spec.instrument_id,
        harmonica_preset=harmonica_preset,
    )
    return np.stack([tone, tone], axis=1)


def export_score_to_midi(
    doc: ScoreDocument,
    out_path: str | Path,
    instrument_id: str = DEFAULT_INSTRUMENT_ID,
) -> Path:
    """Export quantized ScoreDocument (with merged ties) to a standard General MIDI .mid file."""
    spec = get_instrument_spec(instrument_id)
    tpq = 480
    scale = tpq // TICKS_PER_QUARTER
    score = symusic.Score(tpq)
    score.tempos.append(symusic.Tempo(time=0, qpm=float(doc.bpm)))
    score.time_signatures.append(
        symusic.TimeSignature(time=0, numerator=doc.beats_per_bar, denominator=doc.beat_unit)
    )
    track = symusic.Track(name=spec.track_name, program=spec.gm_program, is_drum=False)

    active_pitch: int | None = None
    active_start_tick = 0
    for m_idx, measure in enumerate(doc.measures):
        base = m_idx * doc.bar_ticks
        for note in measure.notes:
            st = (base + note.start_tick) * scale
            et = (base + note.end_tick) * scale
            if note.is_rest or note.midi_pitch is None:
                continue
            if note.tied_from_prev and active_pitch == note.midi_pitch:
                if not note.tied_to_next:
                    track.notes.append(
                        symusic.Note(
                            time=active_start_tick,
                            duration=et - active_start_tick,
                            pitch=active_pitch,
                            velocity=96,
                        )
                    )
                    active_pitch = None
            elif note.tied_to_next:
                active_pitch = note.midi_pitch
                active_start_tick = st
            else:
                track.notes.append(
                    symusic.Note(time=st, duration=max(1, et - st), pitch=note.midi_pitch, velocity=96)
                )
    score.tracks.append(track)
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    score.dump_midi(str(target))
    return target

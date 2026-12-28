"""12-Tick-per-quarter Digital Jianpu Intermediate Representation (IR)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

TICKS_PER_QUARTER: int = 12


def beat_ticks_for_unit(beat_unit: int) -> int:
    """Return tick count for one beat unit (4 -> 12 ticks, 8 -> 6 ticks)."""
    return max(1, (TICKS_PER_QUARTER * 4) // max(1, beat_unit))


def bar_total_ticks(beats_per_bar: int, beat_unit: int) -> int:
    """Return total ticks per measure for a given time signature."""
    return max(1, beats_per_bar) * beat_ticks_for_unit(beat_unit)


def _new_note_id() -> str:
    return uuid.uuid4().hex[:10]


@dataclass
class ScoreNote:
    """Quantized Digital Jianpu note or rest atom inside a Measure."""

    midi_pitch: int | None = None
    degree: int = 0
    accidental: str = ""
    octave_shift: int = 0
    start_tick: int = 0
    duration_ticks: int = TICKS_PER_QUARTER
    tied_from_prev: bool = False
    tied_to_next: bool = False
    is_triplet: bool = False
    out_of_range: bool = False
    lyric: str = ""
    source_stem: str = "main"
    note_id: str = field(default_factory=_new_note_id)

    @property
    def is_rest(self) -> bool:
        """True when this atom represents a Jianpu rest ('0')."""
        return self.midi_pitch is None or self.degree == 0

    @property
    def end_tick(self) -> int:
        """Measure-relative end tick."""
        return self.start_tick + self.duration_ticks

    def display_token(self) -> str:
        """Compact human-readable Jianpu label for inspector display."""
        if self.is_rest:
            return "0"
        if self.octave_shift > 0:
            oct_mark = "'" * self.octave_shift
        elif self.octave_shift < 0:
            oct_mark = "." * (-self.octave_shift)
        else:
            oct_mark = ""
        return f"{self.accidental}{self.degree}{oct_mark}"


@dataclass
class Measure:
    """Single bar of Digital Jianpu containing gapless beat-aligned ScoreNotes."""

    number: int
    total_ticks: int = 48
    key_change: str | None = None
    notes: list[ScoreNote] = field(default_factory=list)


@dataclass
class ScoreDocument:
    """Complete Digital Jianpu score document with timing, key, and harmonica metadata."""

    title: str = "未命名曲谱"
    credit: str = ""
    key_signature: str = "C"
    notation_mode: str = "movable_do"
    beats_per_bar: int = 4
    beat_unit: int = 4
    bpm: float = 96.0
    first_downbeat_sec: float = 0.0
    harmonica_preset: str = "chromatic_12"
    transpose_semitones: int = 0
    show_chromatic_slide: bool = False
    audio_path: str = ""
    measures: list[Measure] = field(default_factory=list)

    @property
    def display_key(self) -> str:
        """Displayed Jianpu header tonic ('C' in Fixed-C mode, otherwise key_signature)."""
        return "C" if self.notation_mode == "fixed_c" else self.key_signature

    @property
    def bar_ticks(self) -> int:
        """Total 12-tick grid units per measure."""
        return bar_total_ticks(self.beats_per_bar, self.beat_unit)

    @property
    def seconds_per_tick(self) -> float:
        """Duration in seconds of a single 1/12-quarter tick."""
        return 60.0 / (max(1.0, self.bpm) * TICKS_PER_QUARTER)

    @property
    def total_duration_sec(self) -> float:
        """End timestamp in seconds of the final measure."""
        return self.tick_to_seconds(len(self.measures), 0.0)

    def all_notes(self) -> list[tuple[int, ScoreNote]]:
        """Flat ordered list of (measure_index, ScoreNote) across the entire score."""
        return [
            (m_idx, note)
            for m_idx, measure in enumerate(self.measures)
            for note in measure.notes
        ]

    def tick_to_seconds(self, measure_idx: int, tick_in_measure: float) -> float:
        """Convert (measure_idx, tick_in_measure) into playback timestamp in seconds."""
        abs_ticks = measure_idx * self.bar_ticks + float(tick_in_measure)
        return self.first_downbeat_sec + abs_ticks * self.seconds_per_tick

    def seconds_to_position(self, time_sec: float) -> tuple[int, float]:
        """Map playback timestamp in seconds to (measure_idx, tick_within_measure)."""
        if not self.measures or time_sec <= self.first_downbeat_sec:
            return 0, 0.0
        rel_ticks = (time_sec - self.first_downbeat_sec) / self.seconds_per_tick
        bt = max(1, self.bar_ticks)
        m_idx = int(rel_ticks // bt)
        return m_idx, rel_ticks - m_idx * bt

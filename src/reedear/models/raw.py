"""Unquantized transcription data structures shared across AI engines and MIDI importers."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class RawNoteEvent:
    """Single unquantized note event in seconds with MIDI pitch and optional lyric/stem metadata."""

    pitch_midi: int
    onset_sec: float
    offset_sec: float
    velocity: int = 90
    confidence: float = 1.0
    source_stem: str = "main"
    lyric: str = ""

    @property
    def duration_sec(self) -> float:
        """Non-negative note duration in seconds."""
        return max(0.0, self.offset_sec - self.onset_sec)


@dataclass
class BeatGrid:
    """Estimated or user-adjusted tempo, meter, first downbeat, and per-beat timestamps."""

    bpm: float = 96.0
    beats_per_bar: int = 4
    beat_unit: int = 4
    first_downbeat_sec: float = 0.0
    beat_times_sec: list[float] = field(default_factory=list)


@dataclass
class TranscribeOptions:
    """User-configurable parameters controlling AI/MIDI melody extraction."""

    engine_id: str = "lite_onnx"
    time_signature: str = "4/4"
    bpm_hint: float | None = None
    first_downbeat_hint: float | None = None
    extract_lyrics: bool = True
    fill_instrumental_gaps: bool = True
    prefer_piano_solo: bool = False


@dataclass
class RawTranscriptionResult:
    """Output produced by a transcription engine or MIDI importer prior to 12-tick quantization."""

    notes: list[RawNoteEvent] = field(default_factory=list)
    beat_grid: BeatGrid = field(default_factory=BeatGrid)
    stem_candidates: dict[str, list[RawNoteEvent]] = field(default_factory=dict)
    detected_title: str = ""

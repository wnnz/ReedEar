"""Device-independent geometry dataclasses for Digital Jianpu sheet layout."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class GlyphLayout:
    """Positioned digit, sustain dash '-', or rest '0' on a score page."""

    note_id: str
    measure_idx: int
    text: str
    accidental: str
    x_center: float
    y_baseline: float
    hit_rect: tuple[float, float, float, float]
    beam_count: int = 0
    octave_shift: int = 0
    has_aug_dot: bool = False
    is_sustain_dash: bool = False
    is_tied_target: bool = False
    is_triplet: bool = False
    out_of_range: bool = False
    requires_slide: bool = False
    lyric: str = ""
    beam_bottom_y: float = 0.0
    slot_index: int = 0


@dataclass
class BeamLine:
    """Horizontal underline beam connecting eighth/sixteenth notes within a beat."""

    x1: float
    x2: float
    y: float


@dataclass
class TieBracket:
    """Flat-top rounded slur/tie bracket above tied notes."""

    x1: float
    x2: float
    y_base: float
    y_top: float


@dataclass
class TripletBracket:
    """Arched top bracket with '3' marking a triplet beat group."""

    x1: float
    x2: float
    y_top: float


@dataclass
class MeasureBox:
    """Bounding box and tick-interpolation span of a single measure."""

    measure_idx: int
    measure_number: int
    x_left: float
    x_right: float
    y_top: float
    y_bottom: float
    key_change: str | None = None
    is_final_bar: bool = False


@dataclass
class RowBox:
    """One horizontal system of up to 4 vertically aligned measures."""

    y_top: float
    y_baseline: float
    y_bottom: float
    measures: list[MeasureBox] = field(default_factory=list)
    glyphs: list[GlyphLayout] = field(default_factory=list)
    beams: list[BeamLine] = field(default_factory=list)
    ties: list[TieBracket] = field(default_factory=list)
    triplets: list[TripletBracket] = field(default_factory=list)


@dataclass
class PageBox:
    """One A4-proportioned page of Digital Jianpu notation."""

    page_index: int
    width: float
    height: float
    has_header: bool
    rows: list[RowBox] = field(default_factory=list)


@dataclass
class ScoreLayoutResult:
    """Complete multi-page layout tree for screen scene and PDF/SVG/PNG exporters."""

    pages: list[PageBox]
    measure_lookup: dict[int, tuple[int, MeasureBox]] = field(default_factory=dict)
    glyph_by_note_id: dict[str, tuple[int, GlyphLayout]] = field(default_factory=dict)

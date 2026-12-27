"""Semantic color palettes for Light screen, Dark screen, and Print PDF/SVG output."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CanvasPalette:
    """Color tokens used by the Jianpu vector renderer and waveform bar."""

    name: str
    paper_bg: str
    surface_bg: str
    border: str
    primary_ink: str
    secondary_ink: str
    tied_note_ink: str
    barline_ink: str
    slur_ink: str
    lyric_ink: str
    accent: str
    selection_bg: str
    selection_border: str
    out_of_range_ink: str
    playhead: str
    waveform_fill: str
    waveform_line: str


LIGHT_CANVAS_PALETTE = CanvasPalette(
    name="light",
    paper_bg="#FAF9F5",
    surface_bg="#F3F4F6",
    border="#E4E4E7",
    primary_ink="#18181B",
    secondary_ink="#52525B",
    tied_note_ink="#8E8E98",
    barline_ink="#27272A",
    slur_ink="#3F3F46",
    lyric_ink="#3F3F46",
    accent="#2563EB",
    selection_bg="#DBEAFE",
    selection_border="#2563EB",
    out_of_range_ink="#DC2626",
    playhead="#EF4444",
    waveform_fill="#93C5FD",
    waveform_line="#2563EB",
)

DARK_CANVAS_PALETTE = CanvasPalette(
    name="dark",
    paper_bg="#1E1F24",
    surface_bg="#16171B",
    border="#2E3038",
    primary_ink="#F4F4F5",
    secondary_ink="#A1A1AA",
    tied_note_ink="#6E707A",
    barline_ink="#D4D4D8",
    slur_ink="#C4C4CC",
    lyric_ink="#D4D4D8",
    accent="#60A5FA",
    selection_bg="#1E3A5F",
    selection_border="#60A5FA",
    out_of_range_ink="#F87171",
    playhead="#F87171",
    waveform_fill="#1D4ED8",
    waveform_line="#60A5FA",
)

PRINT_PALETTE = CanvasPalette(
    name="print",
    paper_bg="#FFFFFF",
    surface_bg="#FFFFFF",
    border="#D4D4D8",
    primary_ink="#111111",
    secondary_ink="#4B5563",
    tied_note_ink="#8A8A93",
    barline_ink="#1F2937",
    slur_ink="#374151",
    lyric_ink="#1F2937",
    accent="#111111",
    selection_bg="#FFFFFF",
    selection_border="#FFFFFF",
    out_of_range_ink="#111111",
    playhead="#FFFFFF",
    waveform_fill="#FFFFFF",
    waveform_line="#111111",
)

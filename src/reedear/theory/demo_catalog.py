"""Built-in multi-genre showcase scores (Lyrical Instrumental, Vocal Pop + Lyrics/Modulation, Anime 3/4 Waltz)."""

from __future__ import annotations

from reedear.models.raw import BeatGrid, RawNoteEvent
from reedear.models.score import ScoreDocument
from reedear.theory.harmonica_range import build_demo_score, diagnose_and_mark_range
from reedear.theory.key_detector import refresh_score_pitches
from reedear.theory.quantizer import quantize_to_score
from reedear.theory.score_editor import fill_bulk_lyrics

DEMO_IDS: tuple[str, ...] = ("childhood", "vocal_pop", "anime_waltz")


def build_vocal_pop_demo(title: str = "晴风纸飞机（流行带词转调示例）") -> ScoreDocument:
    """8-bar D-major -> E-major modulating pop melody in natural middle register with Chinese lyrics."""
    bpm = 86.0
    q = 60.0 / bpm
    # Bars 1-4 in 1=D (D4=62, E4=64, F#4=66, G4=67, A4=69, B4=71)
    # Bars 5-8 modulate +2 semitones to 1=E (E4=64, F#4=66, G#4=68, B4=71, C#5=73, E5=76)
    spec: list[tuple[int, float, float]] = [
        # Bar 1: 3 5 5 6 5 (5 notes)
        (66, 0.0, 1.0), (69, 1.0, 0.5), (69, 1.5, 0.5), (71, 2.0, 1.0), (69, 3.0, 1.0),
        # Bar 2: 3 2 1 2 - (4 notes)
        (66, 4.0, 0.5), (64, 4.5, 0.5), (62, 5.0, 1.0), (64, 6.0, 2.0),
        # Bar 3: 1 2 3 5 6 5 (6 notes)
        (62, 8.0, 0.5), (64, 8.5, 0.5), (66, 9.0, 1.0), (69, 10.0, 0.5), (71, 10.5, 0.5), (69, 11.0, 1.0),
        # Bar 4: 3 2 1 - (3 notes)
        (66, 12.0, 1.0), (64, 13.0, 1.0), (62, 14.0, 2.0),
        # Bar 5 (Modulates to 1=E!): 3 5 6 1' 6 5 (6 notes)
        (68, 16.0, 1.0), (71, 17.0, 0.5), (73, 17.5, 0.5), (76, 18.0, 1.0), (73, 19.0, 0.5), (71, 19.5, 0.5),
        # Bar 6: 5 3 2 - (3 notes)
        (71, 20.0, 1.0), (68, 21.0, 1.0), (66, 22.0, 2.0),
        # Bar 7: 1 2 3 5 3 2 (6 notes)
        (64, 24.0, 0.5), (66, 24.5, 0.5), (68, 25.0, 1.0), (71, 26.0, 1.0), (68, 27.0, 0.5), (66, 27.5, 0.5),
        # Bar 8: 1 - - 0 (1 note -> total 34 notes, or 2-note cadence 2 1 - 0)
        (66, 28.0, 1.0), (64, 29.0, 2.0),
    ]
    raw = [RawNoteEvent(p, st * q, max((st + 0.12) * q, (st + d) * q - 0.04)) for p, st, d in spec]
    doc = quantize_to_score(
        raw,
        BeatGrid(bpm=bpm, beats_per_bar=4, beat_unit=4, first_downbeat_sec=0.0),
        title=title,
        key_override="D",
        notation_mode="movable_do",
        harmonica_preset="chromatic_12",
    )
    if len(doc.measures) >= 5:
        doc.measures[4].key_change = "E"
        refresh_score_pitches(doc)
    lyrics = "微风轻轻吹过窗台边纸飞机掠过晴天追着晨光飞向远方海面星光落在你肩心愿停在夏天"
    fill_bulk_lyrics(doc, lyrics)
    diagnose_and_mark_range(doc)
    return doc


def build_anime_waltz_demo(title: str = "星之圆舞曲（动漫三拍子含三连音）") -> ScoreDocument:
    """8-bar F-major 3/4 anime waltz featuring triplet ornaments and chromatic #4 passing tone."""
    bpm = 104.0
    q = 60.0 / bpm
    t3 = 1.0 / 3.0
    # F major: F4=65(1), G4=67(2), A4=69(3), Bb4=70(4), B4=71(#4), C5=72(5), D5=74(6), E5=76(7), F5=77(1')
    spec: list[tuple[int, float, float]] = [
        # Bar 1 (3/4): 5 | 1' (triplet: 7 1' 2') 1'
        (72, 0.0, 1.0), (76, 1.0, t3), (77, 1.0 + t3, t3), (79, 1.0 + 2 * t3, t3), (77, 2.0, 1.0),
        # Bar 2: 6 5 #4 (chromatic passing tone!)
        (74, 3.0, 1.0), (72, 4.0, 1.0), (71, 5.0, 1.0),
        # Bar 3: 5 - 3
        (72, 6.0, 2.0), (69, 8.0, 1.0),
        # Bar 4: 2 - -
        (67, 9.0, 3.0),
        # Bar 5: 4 (triplet: 3 4 5) 6
        (70, 12.0, 1.0), (69, 13.0, t3), (70, 13.0 + t3, t3), (72, 13.0 + 2 * t3, t3), (74, 14.0, 1.0),
        # Bar 6: 5 1' 7
        (72, 15.0, 1.0), (77, 16.0, 1.0), (76, 17.0, 1.0),
        # Bar 7: 1' 6 5
        (77, 18.0, 1.0), (74, 19.0, 1.0), (72, 20.0, 1.0),
        # Bar 8: 1' - -
        (77, 21.0, 3.0),
    ]
    raw = [RawNoteEvent(p, st * q, (st + d - 0.008) * q) for p, st, d in spec]
    doc = quantize_to_score(
        raw,
        BeatGrid(bpm=bpm, beats_per_bar=3, beat_unit=4, first_downbeat_sec=0.0),
        title=title,
        key_override="F",
        notation_mode="movable_do",
        harmonica_preset="chromatic_12",
    )
    doc.show_chromatic_slide = True
    diagnose_and_mark_range(doc)
    return doc


def build_demo_by_id(demo_id: str, title_override: str = "") -> ScoreDocument:
    """Build one of the 3 built-in demo scores by identifier."""
    if demo_id == "vocal_pop":
        return build_vocal_pop_demo(title_override or "晴风纸飞机（流行带词转调示例）")
    if demo_id == "anime_waltz":
        return build_anime_waltz_demo(title_override or "星之圆舞曲（动漫三拍子含三连音）")
    return build_demo_score(title_override or "童年（示例曲谱）")

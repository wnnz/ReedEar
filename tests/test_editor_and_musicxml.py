"""Tests for interactive Jianpu note split/merge/degree/tie, CJK & LRC bulk lyrics, and MusicXML 4.0 export."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from reedear.theory.demo_catalog import DEMO_IDS, build_demo_by_id
from reedear.theory.musicxml_exporter import serialize_score_musicxml, write_score_musicxml
from reedear.theory.score_editor import (
    fill_bulk_lyrics,
    merge_with_next_note,
    set_notes_degree,
    split_note_in_half,
    toggle_tie_to_next,
)


def test_split_and_merge_notes_conserve_measure_ticks() -> None:
    doc = build_demo_by_id("childhood")
    bar2 = doc.measures[1]
    orig_count = len(bar2.notes)
    first_note = bar2.notes[0]
    assert first_note.duration_ticks == 12

    split_ids = split_note_in_half(doc, first_note.note_id)
    assert split_ids is not None
    assert len(bar2.notes) == orig_count + 1
    assert bar2.notes[0].duration_ticks == 6
    assert bar2.notes[1].duration_ticks == 6
    assert sum(n.duration_ticks for n in bar2.notes) == bar2.total_ticks

    merged = merge_with_next_note(doc, bar2.notes[0].note_id)
    assert merged is True
    assert len(bar2.notes) == orig_count
    assert bar2.notes[0].duration_ticks == 12
    assert sum(n.duration_ticks for n in bar2.notes) == bar2.total_ticks


def test_direct_degree_entry_and_tie_toggle() -> None:
    doc = build_demo_by_id("childhood")
    target = doc.measures[1].notes[0]
    assert set_notes_degree(doc, {target.note_id}, 5) is True
    assert target.degree == 5
    assert target.midi_pitch == 67

    assert toggle_tie_to_next(doc, target.note_id) is True
    assert target.tied_to_next is True
    assert doc.measures[1].notes[1].tied_from_prev is True
    assert doc.measures[1].notes[1].midi_pitch == 67

    assert toggle_tie_to_next(doc, target.note_id) is True
    assert target.tied_to_next is False
    assert doc.measures[1].notes[1].tied_from_prev is False


def test_bulk_cjk_and_lrc_lyrics_skip_rests_and_ties() -> None:
    doc = build_demo_by_id("childhood")
    filled = fill_bulk_lyrics(doc, "池塘边的榕树上，知了在声声叫着夏天！")
    assert filled == 16
    # Rests in Bar 1 must remain lyric-free
    assert doc.measures[0].notes[0].is_rest and doc.measures[0].notes[0].lyric == ""
    # Tied continuation in Bar 3 must remain lyric-free
    tied_targets = [n for _, n in doc.all_notes() if n.tied_from_prev]
    assert tied_targets and all(n.lyric == "" for n in tied_targets)

    # Timestamped LRC lines align to phrases
    for _, n in doc.all_notes():
        n.lyric = ""
    lrc = "[ti:童年]\n[00:01.80]池塘边\n[00:06.10]榕树上"
    lrc_filled = fill_bulk_lyrics(doc, lrc)
    assert lrc_filled == 6
    non_empty = [n.lyric for _, n in doc.all_notes() if n.lyric]
    assert non_empty == ["池", "塘", "边", "榕", "树", "上"]


def test_musicxml_export_valid_for_all_demo_genres(tmp_path: Path) -> None:
    for demo_id in DEMO_IDS:
        doc = build_demo_by_id(demo_id)
        xml_str = serialize_score_musicxml(doc)
        tree = ET.fromstring(xml_str.split("?>\n", 1)[1].split("<!DOCTYPE", 1)[1].split(">\n", 1)[1])
        assert tree.tag == "score-partwise"
        measures = tree.findall("./part/measure")
        assert len(measures) == len(doc.measures)
        assert tree.find(".//bar-style") is not None

    pop_doc = build_demo_by_id("vocal_pop")
    out_file = write_score_musicxml(pop_doc, tmp_path / "pop.musicxml")
    assert out_file.exists()
    text = out_file.read_text(encoding="utf-8")
    assert "<lyric" in text
    assert "<fifths>2</fifths>" in text or "<fifths>3</fifths>" in text

    waltz_doc = build_demo_by_id("anime_waltz")
    waltz_xml = serialize_score_musicxml(waltz_doc)
    assert "<time-modification>" in waltz_xml
    assert "<beats>3</beats>" in waltz_xml

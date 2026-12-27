"""Pure-Python MusicXML 4.0 (.musicxml) score exporter for MuseScore / Finale / Dorico."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from reedear.models.score import Measure, ScoreDocument, ScoreNote

_KEY_TO_FIFTHS: dict[str, int] = {
    "C": 0,
    "G": 1,
    "D": 2,
    "A": 3,
    "E": 4,
    "B": 5,
    "#F": 6,
    "#C": 7,
    "F": -1,
    "bB": -2,
    "bE": -3,
    "bA": -4,
}

_PC_TO_STEP_ALTER_SHARP: tuple[tuple[str, int], ...] = (
    ("C", 0),
    ("C", 1),
    ("D", 0),
    ("D", 1),
    ("E", 0),
    ("F", 0),
    ("F", 1),
    ("G", 0),
    ("G", 1),
    ("A", 0),
    ("A", 1),
    ("B", 0),
)
_PC_TO_STEP_ALTER_FLAT: tuple[tuple[str, int], ...] = (
    ("C", 0),
    ("D", -1),
    ("D", 0),
    ("E", -1),
    ("E", 0),
    ("F", 0),
    ("G", -1),
    ("G", 0),
    ("A", -1),
    ("A", 0),
    ("B", -1),
    ("B", 0),
)


def _ticks_to_xml_type(dur_ticks: int) -> tuple[str, bool]:
    mapping: dict[int, tuple[str, bool]] = {
        48: ("whole", False),
        36: ("half", True),
        24: ("half", False),
        18: ("quarter", True),
        12: ("quarter", False),
        9: ("eighth", True),
        6: ("eighth", False),
        4: ("eighth", False),
        3: ("16th", False),
        2: ("16th", False),
    }
    return mapping.get(dur_ticks, ("quarter" if dur_ticks >= 10 else "eighth", False))


def _append_measure_attributes(
    m_el: ET.Element,
    doc: ScoreDocument,
    measure: Measure,
    is_first: bool,
) -> None:
    if not is_first and not measure.key_change:
        return
    attrs = ET.SubElement(m_el, "attributes")
    if is_first:
        ET.SubElement(attrs, "divisions").text = "12"
    key_name = measure.key_change or doc.key_signature
    key_el = ET.SubElement(attrs, "key")
    ET.SubElement(key_el, "fifths").text = str(_KEY_TO_FIFTHS.get(key_name, 0))
    if is_first:
        time_el = ET.SubElement(attrs, "time")
        ET.SubElement(time_el, "beats").text = str(doc.beats_per_bar)
        ET.SubElement(time_el, "beat-type").text = str(doc.beat_unit)
        clef_el = ET.SubElement(attrs, "clef")
        ET.SubElement(clef_el, "sign").text = "G"
        ET.SubElement(clef_el, "line").text = "2"
        direction = ET.SubElement(m_el, "direction", placement="above")
        d_type = ET.SubElement(direction, "direction-type")
        metro = ET.SubElement(d_type, "metronome")
        ET.SubElement(metro, "beat-unit").text = "quarter"
        ET.SubElement(metro, "per-minute").text = str(round(doc.bpm))
        ET.SubElement(direction, "sound", tempo=f"{doc.bpm:.1f}")


def _append_note_element(
    m_el: ET.Element,
    note: ScoreNote,
    use_flats: bool,
) -> None:
    n_el = ET.SubElement(m_el, "note")
    if note.is_rest or note.midi_pitch is None:
        ET.SubElement(n_el, "rest")
    else:
        pitch_el = ET.SubElement(n_el, "pitch")
        pc = note.midi_pitch % 12
        octave = (note.midi_pitch // 12) - 1
        table = _PC_TO_STEP_ALTER_FLAT if use_flats else _PC_TO_STEP_ALTER_SHARP
        step, alter = table[pc]
        ET.SubElement(pitch_el, "step").text = step
        if alter != 0:
            ET.SubElement(pitch_el, "alter").text = str(alter)
        ET.SubElement(pitch_el, "octave").text = str(octave)
        if note.tied_from_prev:
            ET.SubElement(n_el, "tie", type="stop")
        if note.tied_to_next:
            ET.SubElement(n_el, "tie", type="start")

    ET.SubElement(n_el, "duration").text = str(max(1, note.duration_ticks))
    ET.SubElement(n_el, "voice").text = "1"
    note_type, has_dot = _ticks_to_xml_type(note.duration_ticks)
    ET.SubElement(n_el, "type").text = note_type
    if has_dot:
        ET.SubElement(n_el, "dot")
    if note.is_triplet:
        tm = ET.SubElement(n_el, "time-modification")
        ET.SubElement(tm, "actual-notes").text = "3"
        ET.SubElement(tm, "normal-notes").text = "2"

    if not note.is_rest and (note.tied_from_prev or note.tied_to_next or note.is_triplet):
        notations = ET.SubElement(n_el, "notations")
        if note.tied_from_prev:
            ET.SubElement(notations, "tied", type="stop")
        if note.tied_to_next:
            ET.SubElement(notations, "tied", type="start")

    if note.lyric:
        lyric_el = ET.SubElement(n_el, "lyric", number="1")
        ET.SubElement(lyric_el, "syllabic").text = "single"
        ET.SubElement(lyric_el, "text").text = note.lyric


def serialize_score_musicxml(doc: ScoreDocument) -> str:
    """Serialize ScoreDocument into a complete MusicXML 4.0 UTF-8 XML string."""
    root = ET.Element("score-partwise", version="4.0")
    work = ET.SubElement(root, "work")
    ET.SubElement(work, "work-title").text = doc.title or "Untitled"
    if doc.credit:
        ident = ET.SubElement(root, "identification")
        ET.SubElement(ident, "creator", type="arranger").text = doc.credit

    part_list = ET.SubElement(root, "part-list")
    sp = ET.SubElement(part_list, "score-part", id="P1")
    ET.SubElement(sp, "part-name").text = "Harmonica"
    part = ET.SubElement(root, "part", id="P1")

    active_key = doc.key_signature
    total_m = len(doc.measures)
    for idx, measure in enumerate(doc.measures):
        if measure.key_change:
            active_key = measure.key_change
        use_flats = _KEY_TO_FIFTHS.get(active_key, 0) < 0
        m_el = ET.SubElement(part, "measure", number=str(measure.number))
        _append_measure_attributes(m_el, doc, measure, is_first=(idx == 0))
        for note in measure.notes:
            _append_note_element(m_el, note, use_flats)
        if idx == total_m - 1:
            bar_el = ET.SubElement(m_el, "barline", location="right")
            ET.SubElement(bar_el, "bar-style").text = "light-heavy"

    ET.indent(root, space="  ")
    xml_body = ET.tostring(root, encoding="unicode")
    header = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
        '"http://www.musicxml.org/dtds/partwise.dtd">\n'
    )
    return header + xml_body + "\n"


def write_score_musicxml(doc: ScoreDocument, out_path: str | Path) -> Path:
    """Write ScoreDocument to a .musicxml file on disk."""
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(serialize_score_musicxml(doc), encoding="utf-8")
    return target

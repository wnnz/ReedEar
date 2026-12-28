"""Headless Qt UI tests verifying live theme/language switching, undo stack, and PDF/SVG/PNG export."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from reedear.config import ConfigStore
from reedear.i18n import i18n
from reedear.ui.exporter import (
    export_score_musicxml,
    export_score_pdf,
    export_score_png,
    export_score_svg,
)
from reedear.ui.main_window import ReedEarMainWindow
from reedear.ui.theme import theme_manager


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app  # type: ignore[return-value]


def test_main_window_live_theme_and_language_switch_and_undo(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    store = ConfigStore(tmp_path / "config.json")
    win = ReedEarMainWindow(store)

    # 1. Verify initial demo score loaded and multi-genre demo cycling works
    doc = win.studio_page.score_view.document
    assert doc is not None
    assert len(doc.measures) == 8

    # 2. Switch language live zh_CN -> en_US -> zh_CN without restarting
    win.settings_page.sel_lang.set_value("en_US")
    win.settings_page._on_lang_changed("en_US")
    assert i18n.locale == "en_US"
    assert win.studio_page.toolbar.btn_import.text() == "Import Audio / Video / MIDI"

    win.settings_page._on_lang_changed("zh_CN")
    assert i18n.locale == "zh_CN"
    assert "导入" in win.studio_page.toolbar.btn_import.text()

    # 3. Switch theme live Light -> Dark and verify PDF/SVG/PNG/MusicXML exports
    win.settings_page._on_theme_changed("dark")
    assert theme_manager.palette.name == "dark"
    doc.show_chromatic_slide = True

    pdf_path = export_score_pdf(doc, tmp_path / "demo_dark_mode.pdf")
    svg_path = export_score_svg(doc, tmp_path / "demo_dark_mode.svg")
    png_path = export_score_png(doc, tmp_path / "demo_dark_mode.png", scale=1.5)
    xml_path = export_score_musicxml(doc, tmp_path / "demo_dark_mode.musicxml")

    assert pdf_path.exists() and pdf_path.read_bytes().startswith(b"%PDF-")
    assert svg_path.exists() and "<svg" in svg_path.read_text(encoding="utf-8")
    assert png_path.exists() and png_path.stat().st_size > 10_000
    assert xml_path.exists() and "<score-partwise" in xml_path.read_text(encoding="utf-8")

    # Corner pixel of exported PNG must remain crisp white (#FFFFFF) despite Dark Mode UI!
    img = QImage(str(png_path))
    assert not img.isNull()
    corner = img.pixelColor(5, 5)
    assert corner.red() == 255 and corner.green() == 255 and corner.blue() == 255

    # 4. Verify pitch shift, split/merge, bulk lyrics, and QUndoStack undo/redo
    sv = win.studio_page.score_view
    first_pitched = next(n for _, n in doc.all_notes() if n.midi_pitch is not None)
    orig_midi = first_pitched.midi_pitch
    sv.select_note_ids({first_pitched.note_id}, audition=False)
    sv.shift_selected_pitch(2)
    assert first_pitched.midi_pitch == orig_midi + 2
    sv.undo_stack.undo()
    assert first_pitched.midi_pitch == orig_midi

    bar2_note = doc.measures[1].notes[0]
    orig_bar2_len = len(doc.measures[1].notes)
    sv.select_note_ids({bar2_note.note_id}, audition=False)
    sv.split_selected_note()
    assert len(doc.measures[1].notes) == orig_bar2_len + 1
    sv.undo_stack.undo()
    assert len(doc.measures[1].notes) == orig_bar2_len

    filled = sv.apply_bulk_lyrics("风吹过夏天")
    assert filled == 5
    sv.undo_stack.undo()
    assert all(n.lyric == "" for _, n in doc.all_notes())

    # 5. Cycle through Vocal Pop + Anime Waltz built-in demos
    win.studio_page.load_demo(show_toast=False)
    assert win.studio_page.score_view.document is not None
    assert any(n.lyric for _, n in win.studio_page.score_view.document.all_notes())
    win.studio_page.load_demo(show_toast=False)
    assert win.studio_page.score_view.document is not None
    assert win.studio_page.score_view.document.beats_per_bar == 3

    theme_manager.apply_theme("light")
    win.close()

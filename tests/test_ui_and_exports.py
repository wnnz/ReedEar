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
from reedear.ui.exporter import export_score_pdf, export_score_png, export_score_svg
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

    # 1. Verify initial demo score loaded into Digital Jianpu canvas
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

    # 3. Switch theme live Light -> Dark and verify PDF/PNG exports stay white-paper PRINT_PALETTE
    win.settings_page._on_theme_changed("dark")
    assert theme_manager.palette.name == "dark"

    pdf_path = export_score_pdf(doc, tmp_path / "demo_dark_mode.pdf")
    svg_path = export_score_svg(doc, tmp_path / "demo_dark_mode.svg")
    png_path = export_score_png(doc, tmp_path / "demo_dark_mode.png", scale=1.5)

    assert pdf_path.exists() and pdf_path.read_bytes().startswith(b"%PDF-")
    assert svg_path.exists() and "<svg" in svg_path.read_text(encoding="utf-8")
    assert png_path.exists() and png_path.stat().st_size > 10_000

    # Corner pixel of exported PNG must remain crisp white (#FFFFFF) despite Dark Mode UI!
    img = QImage(str(png_path))
    assert not img.isNull()
    corner = img.pixelColor(5, 5)
    assert corner.red() == 255 and corner.green() == 255 and corner.blue() == 255

    # 4. Verify interactive note pitch edit + QUndoStack undo/redo
    first_pitched = next(n for _, n in doc.all_notes() if n.midi_pitch is not None)
    orig_midi = first_pitched.midi_pitch
    win.studio_page.score_view._selected_ids = {first_pitched.note_id}
    win.studio_page.score_view.shift_selected_pitch(2)
    assert first_pitched.midi_pitch == orig_midi + 2

    win.studio_page.score_view.undo_stack.undo()
    assert first_pitched.midi_pitch == orig_midi
    win.studio_page.score_view.undo_stack.redo()
    assert first_pitched.midi_pitch == orig_midi + 2

    theme_manager.apply_theme("light")
    win.studio_page.player.close()
    win.close()

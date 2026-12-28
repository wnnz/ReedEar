"""Tests for song-project workflow, library storage migration, slider thumb sync, and UI polish."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
import symusic
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication

from reedear.audio.instruments import (
    DEFAULT_INSTRUMENT_ID,
    MIDI_INSTRUMENTS,
    get_instrument_spec,
    render_instrument_tone,
)
from reedear.audio.synth import export_score_to_midi
from reedear.config import ConfigStore
from reedear.engines.model_manager import MODEL_CATALOG, ModelManager
from reedear.models.project import load_project_file
from reedear.models.workspace import (
    create_song_project,
    delete_song_project,
    discover_projects,
    migrate_projects_storage,
)
from reedear.ui.main_window import ReedEarMainWindow
from reedear.ui.theme import theme_manager


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app  # type: ignore[return-value]


def test_project_creation_discovery_and_library_migration(tmp_path: Path) -> None:
    lib_a = tmp_path / "library_a"
    dummy_wav = tmp_path / "external_song.wav"
    dummy_wav.write_bytes(b"RIFF0000WAVE")

    proj1, copied_media = create_song_project(
        projects_dir=lib_a,
        title="晴天口琴版",
        media_source=dummy_wav,
        harmonica_preset="chromatic_12",
    )
    proj2, _ = create_song_project(
        projects_dir=lib_a,
        title="空白练习曲",
        harmonica_preset="tremolo_24",
    )
    assert proj1.exists() and Path(copied_media).exists()
    assert Path(copied_media).is_relative_to(lib_a)
    assert (proj1.parent / "exports").is_dir()

    found = discover_projects(lib_a, [])
    assert {s.title for s in found} == {"晴天口琴版", "空白练习曲"}

    # Refuse migrating a library into its own child directory
    with pytest.raises(ValueError):
        migrate_projects_storage(lib_a, lib_a / "nested", [str(proj1)])

    # Migrate entire library to a new user-selected directory and verify rewritten paths
    lib_b = tmp_path / "custom_library_b"
    moved_cnt, new_recents = migrate_projects_storage(lib_a, lib_b, [str(proj1), str(proj2)])
    assert moved_cnt == 2
    assert all(Path(r).is_relative_to(lib_b) and Path(r).exists() for r in new_recents)

    relocated_doc, _, _ = load_project_file(Path(new_recents[0]))
    assert Path(relocated_doc.audio_path).is_relative_to(lib_b)
    assert Path(relocated_doc.audio_path).exists()

    delete_song_project(Path(new_recents[1]), lib_b)
    remaining = discover_projects(lib_b, new_recents)
    assert len(remaining) == 1


def test_default_library_landing_project_switch_and_autosave(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    store = ConfigStore(tmp_path / "config.json")
    store.config.projects_dir = str(tmp_path / "user_projects")
    store.save()

    proj_file, _ = create_song_project(store.config.resolved_projects_dir(), "测试曲目一")

    win = ReedEarMainWindow(store)
    # 1. Default landing view on startup must be Local Score Library
    assert win.stackedWidget.currentWidget() is win.library_page

    # 2. Opening a project switches automatically to Score Studio and binds active_project_file
    win.library_page.open_project_requested.emit(str(proj_file))
    assert win.stackedWidget.currentWidget() is win.studio_page
    assert win.studio_page.active_project_file == proj_file.resolve()

    # 3. Editing a note in Studio auto-saves straight into project.reedear.json
    doc = win.studio_page.score_view.document
    assert doc is not None
    first_note = doc.measures[0].notes[0]
    win.studio_page.score_view.select_note_ids({first_note.note_id}, audition=False)
    win.studio_page.score_view.set_selected_degree(5)

    reloaded_doc, _, _ = load_project_file(proj_file)
    assert reloaded_doc.measures[0].notes[0].degree == 5

    # 4. Compact toolbar, isolated canvas sizeHint, and zero heightForWidth prevent resize jumping
    assert not win.hasHeightForWidth()
    assert not win.studio_page.hasHeightForWidth()
    assert win.studio_page.minimumSizeHint().width() < 920
    assert win.studio_page.sizeHint().height() < 800
    assert win.navigationInterface.panel.expandWidth == 180

    # 5. Progress slider circular handle moves proportionally with playback position
    tb = win.studio_page.transport
    tb.slider_seek.resize(300, 24)
    tb.update_position(0.0, 20.0)
    x_start = tb.slider_seek.handle.x()
    tb.update_position(10.0, 20.0)
    x_mid = tb.slider_seek.handle.x()
    tb.update_position(20.0, 20.0)
    x_end = tb.slider_seek.handle.x()
    assert x_start < x_mid < x_end

    # 6. Light theme sets light QApplication Window palette (no dark OS bleed on scroll pages)
    theme_manager.apply_theme("light")
    assert qapp.palette().color(QPalette.ColorRole.Window).lightness() > 200
    win.close()


def test_model_catalog_urls_well_formed(tmp_path: Path) -> None:
    mgr = ModelManager(tmp_path / "models", mirror="hf_mirror")
    specs = {s.weight_id: s for s in MODEL_CATALOG}
    assert specs["basic_pitch_onnx"].hf_repo == "daserge/basic-pitch-onnx"
    assert specs["basic_pitch_onnx"].fallback_urls
    assert "Demucs_v4/5c90dfd2-34c22ccb.th" in specs["demucs_6s_info"].hf_path
    for spec in MODEL_CATALOG:
        url = mgr.build_download_url(spec)
        assert url.startswith("https://hf-mirror.com/")


def test_midi_instrument_switching_default_harmonica_and_export(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    store = ConfigStore(tmp_path / "config.json")
    assert store.config.midi_instrument == DEFAULT_INSTRUMENT_ID == "harmonica"
    assert get_instrument_spec("harmonica").gm_program == 22

    # All 8 built-in instruments synthesize non-silent, distinct waveforms
    harm_wave = render_instrument_tone(69, 0.35, sr=22050, instrument_id="harmonica")
    piano_wave = render_instrument_tone(69, 0.35, sr=22050, instrument_id="piano")
    assert not np.allclose(harm_wave, piano_wave)
    for spec in MIDI_INSTRUMENTS:
        tone = render_instrument_tone(64, 0.25, sr=22050, instrument_id=spec.instrument_id)
        assert float(np.max(np.abs(tone))) > 0.05

    win = ReedEarMainWindow(store)
    assert win.studio_page.transport.sel_instrument.current_value() == "harmonica"
    assert win.settings_page.sel_instrument.current_value() == "harmonica"
    assert win.studio_page.player.instrument_id == "harmonica"

    # Switch instrument to Piano and verify two-way UI/config/player sync + MIDI GM program
    win.studio_page.set_midi_instrument("piano")
    assert store.config.midi_instrument == "piano"
    assert win.studio_page.transport.sel_instrument.current_value() == "piano"
    assert win.settings_page.sel_instrument.current_value() == "piano"
    assert win.studio_page.player.instrument_id == "piano"

    doc = win.studio_page.score_view.document
    assert doc is not None
    default_mid = export_score_to_midi(doc, tmp_path / "harm.mid")
    piano_mid = export_score_to_midi(doc, tmp_path / "piano.mid", instrument_id="piano")
    assert symusic.Score(str(default_mid)).tracks[0].program == 22
    assert symusic.Score(str(piano_mid)).tracks[0].program == 0
    win.close()


def test_engine_selector_before_rerun_dynamic_models_and_card_progress(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    store = ConfigStore(tmp_path / "config.json")
    models_dir = tmp_path / "custom_models"
    models_dir.mkdir(parents=True)
    store.config.models_dir = str(models_dir)
    store.save()

    win = ReedEarMainWindow(store)
    tb = win.studio_page.toolbar

    # 1. Engine selector must sit directly in front of Re-run ("重扒") in Row 1
    row0 = tb.layout().itemAt(0).layout()
    widgets_row0 = [row0.itemAt(i).widget() for i in range(row0.count()) if row0.itemAt(i).widget()]
    assert tb.sel_engine in widgets_row0
    assert tb.btn_retrans in widgets_row0
    assert widgets_row0.index(tb.sel_engine) + 1 == widgets_row0.index(tb.btn_retrans)

    # 2. Simulate downloading Basic Pitch + RMVPE + UVR and verify live update in selector
    (models_dir / "nmp.onnx").write_bytes(b"x" * 512)
    (models_dir / "rmvpe.onnx").write_bytes(b"x" * 512)
    (models_dir / "UVR-MDX-NET-Inst_HQ_3.onnx").write_bytes(b"x" * 512)
    win.models_page.models_changed.emit()

    item_texts = [tb.sel_engine.itemText(i) for i in range(tb.sel_engine.count())]
    joined = " | ".join(item_texts)
    assert "Basic Pitch ONNX" in joined
    assert "UVR MDX-Net + RMVPE" in joined
    assert "RMVPE" in joined
    assert "模型1" not in joined and "Model 1" not in joined
    assert all(("（" in t or "(" in t) for t in item_texts)

    # 3. Verify model cards show descriptions and inline progress/cancel inside clicked card only
    uvr_card = win.models_page._weight_rows["uvr_mdx_vocals"]
    bp_card = win.models_page._weight_rows["basic_pitch_onnx"]
    assert hasattr(uvr_card, "lbl_desc") and uvr_card.lbl_desc.text().strip()
    win.models_page._sync_download_ui("uvr_mdx_vocals", pct=45, detail="UVR (28 MB)")
    assert not uvr_card.progress.isHidden()
    assert uvr_card.progress.value() == 45
    assert not uvr_card.btn_cancel.isHidden()
    assert uvr_card.btn_dl.isHidden()
    assert bp_card.progress.isHidden()
    assert bp_card.btn_cancel.isHidden()

    win.models_page._sync_download_ui("")
    assert uvr_card.progress.isHidden()
    assert uvr_card.btn_cancel.isHidden()

    # 4. Changing model dropdown persists default_engine & Re-run reads exact chosen model + media fallback
    proj_file, _staged_media = create_song_project(
        tmp_path / "rerun_projects",
        "重扒模型联动测试",
        media_source=None,
    )
    media_dir = proj_file.parent / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    fallback_wav = media_dir / "song.wav"
    fallback_wav.write_bytes(b"RIFF0000WAVE")
    win.studio_page.open_file_path(str(proj_file))
    win.studio_page._current_media_path = ""

    captured: list[tuple[str, str]] = []

    def _fake_launch(page, media_path: str) -> None:
        captured.append((page.toolbar.sel_engine.current_value(), media_path))

    monkeypatch_orig = win.studio_page.toolbar.sel_engine
    idx_rmvpe = next(
        i for i in range(monkeypatch_orig.count()) if "RMVPE" in monkeypatch_orig.itemText(i)
    )
    monkeypatch_orig.setCurrentIndex(idx_rmvpe)
    assert store.config.default_engine in ("rmvpe_solo", "vocal_pop")

    from reedear.ui.pages import studio_wiring

    orig_launch = studio_wiring.launch_studio_transcription
    studio_wiring.launch_studio_transcription = _fake_launch  # type: ignore[assignment]
    try:
        win.studio_page.toolbar.btn_retrans.click()
    finally:
        studio_wiring.launch_studio_transcription = orig_launch  # type: ignore[assignment]

    assert len(captured) == 1
    assert captured[0][0] == monkeypatch_orig.current_value()
    assert Path(captured[0][1]).resolve() == fallback_wav.resolve()
    win.close()


def test_eighth_note_decay_bridging_and_anti_false_chord_modulation() -> None:
    from reedear.models.raw import BeatGrid, RawNoteEvent
    from reedear.theory.quantizer import quantize_to_score

    # 8 eighth notes at 103.4 BPM (eighth = 0.290s) whose active neural duration decays at 0.19s
    bpm = 103.4
    eighth = 30.0 / bpm
    pitches = [69, 71, 73, 76, 73, 71, 69, 68]  # 1=A major phrase
    notes = [
        RawNoteEvent(p, i * eighth, i * eighth + 0.19)
        for i, p in enumerate(pitches * 4)
    ]
    # Add 4 bars lingering on D-major triad (D5=74, F#5=78, A4=69) inside an A-major 20-bar piece
    base_t = len(notes) * eighth
    d_phrase = [74, 78, 69, 74, 76, 73, 74, 69] * 4
    notes.extend(
        RawNoteEvent(p, base_t + i * eighth, base_t + i * eighth + 0.20)
        for i, p in enumerate(d_phrase)
    )
    tail_t = base_t + len(d_phrase) * eighth
    notes.extend(
        RawNoteEvent(p, tail_t + i * eighth, tail_t + i * eighth + 0.20)
        for i, p in enumerate(pitches * 4)
    )

    doc = quantize_to_score(notes, BeatGrid(bpm=bpm, beats_per_bar=4, beat_unit=4))
    assert doc.key_signature == "A"
    # First measure must be 8 clean eighth notes (6 ticks each), zero 16th-rest fragmentation!
    m0 = doc.measures[0].notes
    assert len(m0) == 8
    assert all((not n.is_rest and n.duration_ticks == 6) for n in m0)
    # No false 4-bar IV-chord modulation to 1=D
    assert all(m.key_change is None for m in doc.measures)


def test_timeline_regression_sync_and_live_canvas_selection_editing(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    from reedear.models.raw import BeatGrid, RawNoteEvent
    from reedear.theory.quantizer import quantize_to_score
    from reedear.ui.canvas import scene_helpers

    # 1. Simulate a 105.0 BPM song whose coarse tempo estimate was 103.4 BPM with 3.5-beat pickup
    true_bpm = 105.0
    q_sec = 60.0 / true_bpm
    beats = [1.05 + i * q_sec for i in range(80)]
    notes = [
        RawNoteEvent(69 + (i % 5), 1.05 + i * q_sec, 1.05 + (i + 0.9) * q_sec)
        for i in range(64)
    ]
    coarse_grid = BeatGrid(
        bpm=103.4,
        beats_per_bar=4,
        beat_unit=4,
        first_downbeat_sec=beats[0],
        beat_times_sec=beats,
    )
    doc = quantize_to_score(notes, coarse_grid, key_override="A")
    assert abs(doc.bpm - true_bpm) < 0.25
    # End of 64-beat phrase must match original audio timestamp within 40ms (zero 2-second lag!)
    last_m_idx = len(doc.measures) - 1
    for m_i, n in reversed(doc.all_notes()):
        if not n.is_rest:
            synth_t = doc.tick_to_seconds(m_i, n.start_tick)
            assert abs(synth_t - notes[-1].onset_sec) < 0.05
            last_m_idx = m_i
            break
    assert last_m_idx >= 15

    # 2. Verify clicking a note (or sustain dash '-') updates ScorePageGraphicsItem selection live
    store = ConfigStore(tmp_path / "edit_cfg.json")
    win = ReedEarMainWindow(store)
    sv = win.studio_page.score_view
    doc_view = sv.document
    assert doc_view is not None
    page_items = [it for it in sv.scene().items() if isinstance(it, scene_helpers.ScorePageGraphicsItem)]
    assert page_items

    # Select first pitched note and verify live reference inside ScorePageGraphicsItem._selected
    pitched_notes = [n for _, n in doc_view.all_notes() if not n.is_rest]
    target = pitched_notes[0]
    sv.select_note_ids({target.note_id}, audition=False)
    assert target.note_id in page_items[0]._selected

    # Point-click hit-test on a sustain dash '-' selects its exact (note_id, slot_index >= 1)
    dash_glyphs = [
        (p_i, g)
        for p_i, p in enumerate(sv._layout.pages)  # type: ignore[union-attr]
        for r in p.rows
        for g in r.glyphs
        if g.is_sustain_dash
    ]
    assert dash_glyphs
    p_idx, dg = dash_glyphs[0]
    hit_slot = scene_helpers.hit_test_layout_slot(
        sv._layout, sv._page_y_offsets, 24.0 + dg.x_center, sv._page_y_offsets[p_idx] + dg.y_baseline
    )
    assert hit_slot == (dg.note_id, dg.slot_index) and dg.slot_index >= 1

    # Clicking blank whitespace inside a measure still snaps to nearest beat slot (zero dead zones!)
    first_mb = sv._layout.pages[0].rows[0].measures[0]  # type: ignore[union-attr]
    blank_slot = scene_helpers.hit_test_layout_slot(
        sv._layout,
        sv._page_y_offsets,
        24.0 + first_mb.x_right - 3.0,
        sv._page_y_offsets[0] + first_mb.y_top + 15.0,
    )
    assert blank_slot is not None

    # Selecting a sustain dash '-' and clicking degree '3' isolates ONLY that 12-tick beat into '3'
    sv.select_note_ids({dg.note_id}, audition=False, slot=hit_slot)
    assert sv.selected_slot == hit_slot
    win.studio_page.inspector._deg_btns[2].click()
    new_sel = sv.selected_notes()
    assert len(new_sel) == 1 and new_sel[0][1].degree == 3 and new_sel[0][1].duration_ticks == 12

    # Undo restores original multi-beat sustained note AND restores the '-' dash slot selection
    sv.undo_stack.undo()
    assert sv.selected_slot == hit_slot

    # Right/Left arrow navigation steps directly into sustain '-' slots rather than jumping over them
    from reedear.ui.canvas.canvas_keys import step_note_selection

    sv.select_note_ids({dg.note_id}, audition=False, slot=(dg.note_id, 0))
    step_note_selection(sv, 1)
    assert sv.selected_slot == (dg.note_id, 1)

    # Converting a multi-beat note to rest '0' produces individual <= 12-tick selectable rest atoms
    sv.select_note_ids({dg.note_id}, audition=False, slot=(dg.note_id, 0))
    sv.set_selected_rest()
    assert all((not n.is_rest or n.duration_ticks <= 12) for _, n in doc_view.all_notes())
    win.close()


def test_two_instrument_ensemble_duet_and_repeated_notes_no_drop() -> None:
    from reedear.models.raw import BeatGrid, RawNoteEvent
    from reedear.theory.melody_skyline import (
        extract_skyline_melody,
        merge_lead_and_accompaniment,
    )
    from reedear.theory.quantizer import quantize_to_score

    # 1. Pedaled piano right-hand descending 3rds/4ths + repeated same-pitch strikes must NOT drop or glue
    # Beat = 0.5s (120 BPM); eighth = 0.25s
    pedaled_poly = [
        RawNoteEvent(45, 0.00, 2.00, velocity=72),  # Left-hand A2 bass root
        RawNoteEvent(52, 0.25, 2.00, velocity=56),  # Left-hand E3 broken-chord filler (suppressed)
        RawNoteEvent(76, 0.00, 2.00, velocity=94),  # RH E5 (beat 1.0) with 2s damper pedal!
        RawNoteEvent(73, 0.50, 2.00, velocity=66),  # RH C#5 (-3st, softer touch under pedal)
        RawNoteEvent(71, 0.75, 2.00, velocity=65),  # RH B4 (-5st, softer touch under pedal)
        RawNoteEvent(69, 1.00, 2.00, velocity=74),  # RH A4 #1
        RawNoteEvent(69, 1.25, 2.00, velocity=64),  # RH A4 #2 (repeated pitch!)
        RawNoteEvent(69, 1.50, 2.00, velocity=63),  # RH A4 #3 (repeated pitch!)
        RawNoteEvent(69, 1.75, 2.00, velocity=70),  # RH A4 #4 (repeated pitch!)
    ]
    sky = extract_skyline_melody(pedaled_poly, stem_label="piano")
    assert [n.pitch_midi for n in sky] == [76, 73, 71, 69, 69, 69, 69]

    # 2. Two-instrument duet: Primary holds a 1.5s whole/dotted-half note & takes a 0.5s breath
    # while Secondary plays moving eighth notes -> neither moving counter-melody nor short gap is dropped!
    inst_a = [
        RawNoteEvent(76, 2.00, 3.50, velocity=88, source_stem="piano"),  # 1.5s hold
        RawNoteEvent(73, 4.00, 4.50, velocity=86, source_stem="piano"),  # after 0.5s breath
    ]
    inst_b = [
        RawNoteEvent(78, 2.50, 2.75, velocity=84, source_stem="violin"),
        RawNoteEvent(80, 2.75, 3.00, velocity=85, source_stem="violin"),
        RawNoteEvent(81, 3.00, 3.50, velocity=88, source_stem="violin"),
        RawNoteEvent(76, 3.50, 3.75, velocity=82, source_stem="violin"),
        RawNoteEvent(74, 3.75, 4.00, velocity=82, source_stem="violin"),
    ]
    duet = sky + merge_lead_and_accompaniment(inst_a, inst_b, min_gap_sec=0.34, total_duration_sec=4.5)
    doc = quantize_to_score(duet, BeatGrid(bpm=120.0, beats_per_bar=4, beat_unit=4), key_override="A")

    # Bar 1 must keep all 4 distinct repeated '1' (A4) eighth notes instead of gluing into 1 half note!
    m0_pitched = [n for n in doc.measures[0].notes if not n.is_rest]
    assert len(m0_pitched) == 7
    assert sum(1 for n in m0_pitched if n.midi_pitch == 69) == 4
    # Bar 2 must contain Instrument A's beat-1 attack PLUS all 5 moving Violin counter-melody/gap notes!
    m1_pitched = [n for n in doc.measures[1].notes if not n.is_rest]
    assert len(m1_pitched) == 6


def test_user_selectable_main_vs_sub_melody_and_instrument_voices(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    from reedear.models.project import save_project_file
    from reedear.models.raw import BeatGrid, RawNoteEvent
    from reedear.theory.melody_skyline import extract_skyline_melody, extract_sub_melody
    from reedear.theory.quantizer import quantize_to_score

    # 1. Held top lead note (B5=83 for 2s) + pulsing inner ostinato (A4=69 eighth notes):
    #    pure_lead=True keeps B5 clean & un-mixed, while extract_sub_melody isolates the A4 inner voice!
    poly = [
        RawNoteEvent(83, 0.00, 2.00, velocity=92),
        RawNoteEvent(69, 0.25, 0.50, velocity=64),
        RawNoteEvent(69, 0.50, 0.75, velocity=63),
        RawNoteEvent(69, 0.75, 1.00, velocity=64),
        RawNoteEvent(69, 1.00, 1.25, velocity=62),
        RawNoteEvent(81, 2.00, 4.00, velocity=90),
        RawNoteEvent(68, 2.25, 2.50, velocity=62),
        RawNoteEvent(68, 2.50, 2.75, velocity=61),
    ]
    pure_lead = extract_skyline_melody(poly, stem_label="piano", pure_lead=True)
    sub_voice = extract_sub_melody(poly, pure_lead, stem_label="sub_melody")
    assert [n.pitch_midi for n in pure_lead] == [83, 81]
    assert len(sub_voice) >= 4 and all(n.pitch_midi in (68, 69) for n in sub_voice)

    # 2. Save a multi-voice project and verify instant whole-score & per-measure voice switching in UI
    violin_voice = [
        RawNoteEvent(76, 0.00, 1.00, velocity=88, source_stem="violin"),
        RawNoteEvent(78, 1.00, 2.00, velocity=88, source_stem="violin"),
        RawNoteEvent(80, 2.00, 4.00, velocity=88, source_stem="violin"),
    ]
    stems = {
        "lead_pure": pure_lead,
        "piano": pure_lead,
        "violin": violin_voice,
        "sub_melody": sub_voice,
    }
    doc = quantize_to_score(pure_lead, BeatGrid(bpm=120.0, beats_per_bar=4, beat_unit=4), key_override="A")
    proj_file = save_project_file(tmp_path / "voices_test.reedear.json", doc, pure_lead, stems)

    store = ConfigStore(tmp_path / "voice_cfg.json")
    store.config.auto_fold_octaves = False
    win = ReedEarMainWindow(store)
    win.studio_page.open_file_path(str(proj_file))

    tb = win.studio_page.toolbar
    assert not tb.sel_voice.isHidden()
    assert tb.sel_voice.count() == 4
    assert tb.sel_voice.current_value() == "lead_pure"

    # Whole-score instant switch to Violin voice -> Bar 1 beat 1 becomes E5 (76), and Undo restores B5 (83)!
    tb.sel_voice.set_value("violin")
    tb.voice_changed.emit("violin")
    cur_doc = win.studio_page.score_view.document
    assert cur_doc is not None
    assert cur_doc.measures[0].notes[0].midi_pitch == 76

    win.studio_page.score_view.undo_stack.undo()
    assert cur_doc.measures[0].notes[0].midi_pitch == 83

    # Per-measure switch: select ONLY Bar 2 and switch it to Violin while Bar 1 stays B5 (83)!
    bar2_note = cur_doc.measures[1].notes[0]
    win.studio_page.score_view.select_note_ids({bar2_note.note_id}, audition=False)
    win.studio_page._on_stem_switch("violin")
    assert cur_doc.measures[0].notes[0].midi_pitch == 83
    assert cur_doc.measures[1].notes[0].midi_pitch == 80
    win.close()



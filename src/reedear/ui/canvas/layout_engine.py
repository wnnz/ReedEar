"""Grid-aligned 4-measures-per-row Digital Jianpu layout engine."""

from __future__ import annotations

from reedear.models.score import (
    TICKS_PER_QUARTER,
    Measure,
    ScoreDocument,
    ScoreNote,
    beat_ticks_for_unit,
)
from reedear.ui.canvas.layout_types import (
    BeamLine,
    GlyphLayout,
    MeasureBox,
    PageBox,
    RowBox,
    ScoreLayoutResult,
    TieBracket,
    TripletBracket,
)

PAGE_WIDTH = 920.0
PAGE_HEIGHT = 1295.0
MARGIN_X = 52.0
MEASURES_PER_ROW = 4
FIRST_PAGE_TOP = 166.0
NEXT_PAGE_TOP = 72.0
PAGE_BOTTOM_LIMIT = 1225.0
_CHROMATIC_SLIDE_PCS = frozenset({1, 3, 6, 8, 10})


def _beam_count_for_ticks(dur_ticks: int) -> int:
    if dur_ticks <= 2:
        return 3
    if dur_ticks <= 3:
        return 2
    if dur_ticks in (4, 6, 9):
        return 1
    return 0


def _expand_note_tokens(note: ScoreNote) -> list[tuple[str, float, int, bool, bool]]:
    """Expand a ScoreNote into (text, rel_tick, beam_cnt, has_dot, is_dash) slots."""
    if note.is_rest:
        if note.duration_ticks >= 24 and note.duration_ticks % 12 == 0:
            slots = note.duration_ticks // 12
            return [("0", float(note.start_tick + i * 12), 0, False, False) for i in range(slots)]
        b_cnt = _beam_count_for_ticks(note.duration_ticks)
        return [("0", float(note.start_tick), b_cnt, note.duration_ticks in (9, 18), False)]

    digit = str(note.degree)
    if note.duration_ticks >= 24 and note.duration_ticks % 12 == 0:
        beats = note.duration_ticks // 12
        out: list[tuple[str, float, int, bool, bool]] = [(digit, float(note.start_tick), 0, False, False)]
        for b in range(1, beats):
            out.append(("-", float(note.start_tick + b * 12), 0, False, True))
        return out

    b_cnt = _beam_count_for_ticks(note.duration_ticks)
    return [(digit, float(note.start_tick), b_cnt, note.duration_ticks in (9, 18), False)]


def _layout_measure_glyphs(
    measure: Measure,
    m_idx: int,
    x_left: float,
    x_right: float,
    y_base: float,
    beat_ticks: int,
) -> tuple[list[GlyphLayout], list[BeamLine], list[TripletBracket]]:
    pad_l, pad_r = 16.0, 14.0
    usable_w = max(40.0, (x_right - x_left) - pad_l - pad_r)

    expanded: list[tuple[ScoreNote, int, str, float, float, int, bool, bool]] = []
    for note in measure.notes:
        tokens = _expand_note_tokens(note)
        per_slot = 12.0 if len(tokens) > 1 else float(max(2, note.duration_ticks))
        for idx, (txt, rel_tick, b_cnt, has_dot, is_dash) in enumerate(tokens):
            expanded.append((note, idx, txt, rel_tick, per_slot**0.72, b_cnt, has_dot, is_dash))

    total_w = sum(item[4] for item in expanded) or 1.0
    glyphs: list[GlyphLayout] = []
    beat_groups: dict[int, list[GlyphLayout]] = {}
    cum_w = 0.0

    for note, idx, txt, rel_tick, weight, b_cnt, has_dot, is_dash in expanded:
        xc = x_left + pad_l + ((cum_w + weight * 0.38) / total_w) * usable_w
        cum_w += weight
        is_head = idx == 0 and not is_dash and not note.is_rest
        slide = bool(is_head and note.midi_pitch is not None and (note.midi_pitch % 12) in _CHROMATIC_SLIDE_PCS)
        g = GlyphLayout(
            note_id=note.note_id,
            measure_idx=m_idx,
            text=txt,
            accidental=(note.accidental if is_head else ""),
            x_center=xc,
            y_baseline=y_base,
            hit_rect=(xc - 15.0, y_base - 28.0, 30.0, 50.0),
            beam_count=b_cnt,
            octave_shift=(note.octave_shift if is_head else 0),
            has_aug_dot=has_dot,
            is_sustain_dash=is_dash,
            is_tied_target=(note.tied_from_prev and idx == 0),
            is_triplet=(note.is_triplet and idx == 0),
            out_of_range=(note.out_of_range and idx == 0),
            requires_slide=slide,
            lyric=(note.lyric if idx == 0 else ""),
            beam_bottom_y=y_base + 7.0 + (b_cnt * 4.2 if b_cnt > 0 else 0.0),
            slot_index=idx,
        )
        glyphs.append(g)
        if b_cnt > 0:
            beat_idx = int(rel_tick) // max(6, beat_ticks)
            beat_groups.setdefault(beat_idx, []).append(g)

    return glyphs, _build_beat_beams(beat_groups, y_base), _build_triplets(beat_groups, y_base)


def _build_triplets(beat_groups: dict[int, list[GlyphLayout]], y_base: float) -> list[TripletBracket]:
    brackets: list[TripletBracket] = []
    for grp in beat_groups.values():
        tri = [g for g in grp if g.is_triplet]
        if len(tri) >= 2:
            max_oct = max((max(0, g.octave_shift) for g in tri), default=0)
            y_top = y_base - 26.0 - max_oct * 4.8
            brackets.append(TripletBracket(tri[0].x_center - 6.0, tri[-1].x_center + 6.0, y_top))
    return brackets


def _build_beat_beams(beat_groups: dict[int, list[GlyphLayout]], y_base: float) -> list[BeamLine]:
    beams: list[BeamLine] = []
    half_w = 7.5
    for grp in beat_groups.values():
        max_level = max((g.beam_count for g in grp), default=0)
        for level in range(1, max_level + 1):
            y_line = y_base + 6.5 + (level - 1) * 4.2
            run: list[GlyphLayout] = []
            for g in grp:
                if g.beam_count >= level:
                    run.append(g)
                elif run:
                    beams.append(_beam_for_run(run, y_line, half_w))
                    run = []
            if run:
                beams.append(_beam_for_run(run, y_line, half_w))
    return beams


def _beam_for_run(run: list[GlyphLayout], y_line: float, half_w: float) -> BeamLine:
    if len(run) == 1:
        return BeamLine(run[0].x_center - half_w, run[0].x_center + half_w, y_line)
    return BeamLine(run[0].x_center - half_w + 1.0, run[-1].x_center + half_w - 1.0, y_line)


def _attach_row_ties(
    doc: ScoreDocument,
    row_measures: list[int],
    row: RowBox,
    primary_glyph_map: dict[str, GlyphLayout],
) -> None:
    row_note_seq = [n for m_idx in row_measures for n in doc.measures[m_idx].notes]
    for idx, note in enumerate(row_note_seq):
        if not note.tied_to_next or note.is_rest:
            continue
        g1 = primary_glyph_map.get(note.note_id)
        if g1 is None:
            continue
        top_clear = min(g1.y_baseline - 23.0, g1.y_baseline - 22.0 - max(0, g1.octave_shift) * 5.0)
        if idx + 1 < len(row_note_seq) and (g2 := primary_glyph_map.get(row_note_seq[idx + 1].note_id)):
            top_clear = min(top_clear, g2.y_baseline - 22.0 - max(0, g2.octave_shift) * 5.0)
            row.ties.append(TieBracket(g1.x_center + 2.0, g2.x_center - 2.0, top_clear + 6.0, top_clear))
        else:
            row.ties.append(TieBracket(g1.x_center + 2.0, row.measures[-1].x_right - 4.0, top_clear + 6.0, top_clear))


def _build_single_row(
    doc: ScoreDocument,
    row_m_indices: list[int],
    y_cursor: float,
    row_height: float,
    col_w: float,
    beat_t: int,
    has_lyrics: bool,
    page_idx: int,
    measure_lookup: dict[int, tuple[int, MeasureBox]],
    glyph_by_note_id: dict[str, tuple[int, GlyphLayout]],
) -> RowBox:
    y_base = y_cursor + 40.0
    row = RowBox(y_top=y_cursor, y_baseline=y_base, y_bottom=y_cursor + row_height)
    primary_map: dict[str, GlyphLayout] = {}
    last_m_idx = len(doc.measures) - 1
    for col_idx, m_idx in enumerate(row_m_indices):
        measure = doc.measures[m_idx]
        xl = MARGIN_X + col_idx * col_w
        xr = xl + col_w
        mbox = MeasureBox(
            measure_idx=m_idx,
            measure_number=measure.number,
            x_left=xl,
            x_right=xr,
            y_top=y_base - 24.0,
            y_bottom=y_base + (38.0 if has_lyrics else 20.0),
            key_change=measure.key_change,
            is_final_bar=(m_idx == last_m_idx),
        )
        row.measures.append(mbox)
        measure_lookup[m_idx] = (page_idx, mbox)
        m_glyphs, m_beams, m_trips = _layout_measure_glyphs(measure, m_idx, xl, xr, y_base, beat_t)
        for g in m_glyphs:
            row.glyphs.append(g)
            if not g.is_sustain_dash and g.note_id not in primary_map:
                primary_map[g.note_id] = g
                glyph_by_note_id[g.note_id] = (page_idx, g)
        row.beams.extend(m_beams)
        row.triplets.extend(m_trips)
    _attach_row_ties(doc, row_m_indices, row, primary_map)
    return row


def compute_score_layout(doc: ScoreDocument) -> ScoreLayoutResult:
    """Compute multi-page, 4-measures-per-row vector layout for ScoreDocument."""
    has_lyrics = any(bool(n.lyric) for _, n in doc.all_notes())
    row_height = 100.0 if has_lyrics else 80.0
    col_w = (PAGE_WIDTH - 2.0 * MARGIN_X) / MEASURES_PER_ROW
    beat_t = TICKS_PER_QUARTER if doc.beat_unit == 4 else beat_ticks_for_unit(doc.beat_unit)

    pages: list[PageBox] = []
    measure_lookup: dict[int, tuple[int, MeasureBox]] = {}
    glyph_by_note_id: dict[str, tuple[int, GlyphLayout]] = {}

    total_m = len(doc.measures)
    if total_m == 0:
        return ScoreLayoutResult(pages=[PageBox(0, PAGE_WIDTH, PAGE_HEIGHT, True, [])])

    cur_page = PageBox(0, PAGE_WIDTH, PAGE_HEIGHT, True, [])
    y_cursor = FIRST_PAGE_TOP
    for start_m in range(0, total_m, MEASURES_PER_ROW):
        if y_cursor + row_height > PAGE_BOTTOM_LIMIT:
            pages.append(cur_page)
            cur_page = PageBox(len(pages), PAGE_WIDTH, PAGE_HEIGHT, False, [])
            y_cursor = NEXT_PAGE_TOP
        indices = list(range(start_m, min(total_m, start_m + MEASURES_PER_ROW)))
        row = _build_single_row(
            doc, indices, y_cursor, row_height, col_w, beat_t, has_lyrics,
            cur_page.page_index, measure_lookup, glyph_by_note_id,
        )
        cur_page.rows.append(row)
        y_cursor += row_height

    pages.append(cur_page)
    return ScoreLayoutResult(pages=pages, measure_lookup=measure_lookup, glyph_by_note_id=glyph_by_note_id)

"""12-Tick beat-grid rhythm quantizer, vocal scoop cleaner, and Jianpu atom normalizer."""

from __future__ import annotations

from reedear.models.raw import BeatGrid, RawNoteEvent
from reedear.models.score import (
    TICKS_PER_QUARTER,
    Measure,
    ScoreDocument,
    ScoreNote,
    bar_total_ticks,
)
from reedear.theory.key_detector import (
    detect_global_key,
    detect_section_modulations,
    midi_to_jianpu,
)

_STANDARD_ATOMS = (48, 36, 24, 18, 12, 9, 6, 4, 3)


def _enforce_monophony(notes: list[RawNoteEvent]) -> list[RawNoteEvent]:
    ordered = sorted(
        (n for n in notes if n.duration_sec >= 0.025 and 21 <= n.pitch_midi <= 108),
        key=lambda n: (n.onset_sec, -n.pitch_midi),
    )
    mono: list[RawNoteEvent] = []
    for note in ordered:
        cloned = RawNoteEvent(
            pitch_midi=note.pitch_midi,
            onset_sec=note.onset_sec,
            offset_sec=note.offset_sec,
            velocity=note.velocity,
            confidence=note.confidence,
            source_stem=note.source_stem,
            lyric=note.lyric,
        )
        if mono and cloned.onset_sec < mono[-1].offset_sec:
            if cloned.onset_sec - mono[-1].onset_sec < 0.03:
                if cloned.pitch_midi > mono[-1].pitch_midi:
                    mono[-1] = cloned
                continue
            mono[-1].offset_sec = cloned.onset_sec
        mono.append(cloned)
    return mono


def clean_raw_notes(
    notes: list[RawNoteEvent],
    min_duration_sec: float = 0.055,
    scoop_max_sec: float = 0.090,
) -> list[RawNoteEvent]:
    """Filter micro-glitches, absorb <90ms vocal onset scoops, and merge vibrato."""
    mono = _enforce_monophony(notes)
    cleaned: list[RawNoteEvent] = []
    idx = 0
    while idx < len(mono):
        cur = mono[idx]
        if idx + 1 < len(mono):
            nxt = mono[idx + 1]
            gap = nxt.onset_sec - cur.offset_sec
            if (
                cur.duration_sec <= scoop_max_sec
                and nxt.duration_sec >= cur.duration_sec * 1.8
                and gap <= 0.035
                and 1 <= abs(nxt.pitch_midi - cur.pitch_midi) <= 3
            ):
                nxt.onset_sec = cur.onset_sec
                if cur.lyric and not nxt.lyric:
                    nxt.lyric = cur.lyric
                idx += 1
                continue
        if (
            cleaned
            and cur.pitch_midi == cleaned[-1].pitch_midi
            and (cur.onset_sec - cleaned[-1].offset_sec) <= 0.03
            and not cur.lyric
        ):
            cleaned[-1].offset_sec = cur.offset_sec
        elif cur.duration_sec >= min_duration_sec:
            cleaned.append(cur)
        idx += 1
    return cleaned


def _snap_beat_offset(frac_quarters: float) -> tuple[int, bool]:
    """Snap fractional quarter-beat [0..1] to 16th grid {0,3,6,9,12} or triplet {0,4,8,12}."""
    raw_tick = frac_quarters * TICKS_PER_QUARTER
    bin_grid = (0, 3, 6, 9, 12)
    tri_grid = (0, 4, 8, 12)
    best_bin = min(bin_grid, key=lambda g: abs(raw_tick - g))
    best_tri = min(tri_grid, key=lambda g: abs(raw_tick - g))
    if abs(raw_tick - best_tri) + 0.35 < abs(raw_tick - best_bin):
        return best_tri, best_tri in (4, 8)
    return best_bin, False


def _quarters_to_abs_tick(quarters: float) -> tuple[int, bool]:
    whole_q = int(max(0.0, quarters))
    snapped, is_tri = _snap_beat_offset(max(0.0, quarters) - whole_q)
    return whole_q * TICKS_PER_QUARTER + snapped, is_tri


def _decompose_ticks(start_tick: int, dur_ticks: int, bar_ticks: int) -> list[tuple[int, int]]:
    """Split arbitrary tick span within a measure into valid Jianpu rhythmic atoms."""
    atoms: list[tuple[int, int]] = []
    cur = start_tick
    rem = min(dur_ticks, bar_ticks - start_tick)
    while rem > 0:
        beat_rem = TICKS_PER_QUARTER - (cur % TICKS_PER_QUARTER)
        chosen = 0
        if cur % TICKS_PER_QUARTER == 0:
            for cand in _STANDARD_ATOMS:
                if cand <= rem:
                    if cand == 18 and cur + 18 <= bar_ticks:
                        chosen = 18
                        break
                    if cand in (48, 36, 24, 12, 9, 6, 4, 3):
                        chosen = cand
                        break
        else:
            for cand in (9, 6, 4, 3):
                if cand <= min(rem, beat_rem):
                    chosen = cand
                    break
        if chosen == 0:
            chosen = min(rem, beat_rem) if beat_rem > 0 else rem
        atoms.append((cur, chosen))
        cur += chosen
        rem -= chosen
    return atoms


def _fill_measure_notes(
    events: list[tuple[int, int, RawNoteEvent, bool, bool]],
    bar_ticks: int,
    active_key: str,
    notation_mode: str,
) -> list[ScoreNote]:
    """Build complete gapless ScoreNote list (notes + beat-aligned rests) for one measure."""
    out: list[ScoreNote] = []
    cursor = 0
    for st, dur, raw, tie_in, tie_out in sorted(events, key=lambda x: x[0]):
        st = max(cursor, min(bar_ticks, st))
        if st > cursor:
            for r_st, r_dur in _decompose_ticks(cursor, st - cursor, bar_ticks):
                out.append(ScoreNote(midi_pitch=None, degree=0, start_tick=r_st, duration_ticks=r_dur))
            cursor = st
        actual_dur = min(dur, bar_ticks - cursor)
        if actual_dur <= 0:
            continue
        deg, acc, oct_s = midi_to_jianpu(raw.pitch_midi, active_key, notation_mode)
        pieces = _decompose_ticks(cursor, actual_dur, bar_ticks)
        for idx, (p_st, p_dur) in enumerate(pieces):
            out.append(
                ScoreNote(
                    midi_pitch=raw.pitch_midi,
                    degree=deg,
                    accidental=acc,
                    octave_shift=oct_s,
                    start_tick=p_st,
                    duration_ticks=p_dur,
                    tied_from_prev=(tie_in if idx == 0 else True),
                    tied_to_next=(tie_out if idx == len(pieces) - 1 else True),
                    is_triplet=(p_dur == 4),
                    lyric=(raw.lyric if (idx == 0 and not tie_in) else ""),
                    source_stem=raw.source_stem,
                )
            )
        cursor += actual_dur

    if cursor < bar_ticks:
        for r_st, r_dur in _decompose_ticks(cursor, bar_ticks - cursor, bar_ticks):
            out.append(ScoreNote(midi_pitch=None, degree=0, start_tick=r_st, duration_ticks=r_dur))
    return out


def _partition_into_bars(
    q_events: list[tuple[int, int, RawNoteEvent]],
    bar_ticks: int,
    total_bars: int,
) -> list[list[tuple[int, int, RawNoteEvent, bool, bool]]]:
    per_bar: list[list[tuple[int, int, RawNoteEvent, bool, bool]]] = [[] for _ in range(total_bars)]
    for t0, dur, raw in q_events:
        cur, end, first_seg = t0, t0 + dur, True
        while cur < end:
            b_idx = cur // bar_ticks
            if b_idx >= total_bars:
                break
            seg_end = min(end, (b_idx + 1) * bar_ticks)
            per_bar[b_idx].append(
                (cur - b_idx * bar_ticks, seg_end - cur, raw, not first_seg, seg_end < end)
            )
            cur = seg_end
            first_seg = False
    return per_bar


def _snap_events_to_ticks(
    cleaned: list[RawNoteEvent],
    beat_grid: BeatGrid,
    pickup_shift_q: float,
) -> list[tuple[int, int, RawNoteEvent]]:
    from reedear.theory.beat_warp import sec_to_warped_quarters

    q_events: list[tuple[int, int, RawNoteEvent]] = []
    for n in cleaned:
        q0 = sec_to_warped_quarters(n.onset_sec, beat_grid, pickup_shift_q)
        q1 = sec_to_warped_quarters(n.offset_sec, beat_grid, pickup_shift_q)
        t0, _ = _quarters_to_abs_tick(q0)
        t1, _ = _quarters_to_abs_tick(q1)
        dur = max(3, t1 - t0)
        if q_events and t0 < q_events[-1][0] + q_events[-1][1]:
            prev_t0, _, prev_n = q_events[-1]
            if t0 - prev_t0 >= 3:
                q_events[-1] = (prev_t0, t0 - prev_t0, prev_n)
            else:
                continue
        q_events.append((t0, dur, n))
    return q_events


def _detect_warped_bar_modulations(
    per_bar: list[list[tuple[int, int, RawNoteEvent, bool, bool]]],
    base_key: str,
    window_bars: int = 4,
) -> dict[int, str]:
    total_bars = len(per_bar)
    if total_bars < window_bars * 2:
        return {}
    synth_notes: list[RawNoteEvent] = []
    for b_idx, bar_evs in enumerate(per_bar):
        for st, dur, raw, _, _ in bar_evs:
            synth_notes.append(
                RawNoteEvent(
                    pitch_midi=raw.pitch_midi,
                    onset_sec=b_idx + st / 48.0,
                    offset_sec=b_idx + (st + dur) / 48.0,
                )
            )
    return detect_section_modulations(synth_notes, 1.0, total_bars, base_key, window_bars=window_bars)


def quantize_to_score(
    raw_notes: list[RawNoteEvent],
    beat_grid: BeatGrid,
    title: str = "未命名曲谱",
    key_override: str | None = None,
    notation_mode: str = "movable_do",
    harmonica_preset: str = "chromatic_12",
    audio_path: str = "",
) -> ScoreDocument:
    """Convert raw notes and BeatGrid into a normalized, bar-aligned ScoreDocument."""
    from reedear.theory.beat_warp import compute_pickup_shift_quarters

    cleaned = clean_raw_notes(raw_notes)
    bpm = max(30.0, min(260.0, beat_grid.bpm))
    bar_ticks = bar_total_ticks(beat_grid.beats_per_bar, beat_grid.beat_unit)
    pickup_q = compute_pickup_shift_quarters(cleaned, beat_grid)
    q_events = _snap_events_to_ticks(cleaned, beat_grid, pickup_q)
    max_tick = max((t0 + dur for t0, dur, _ in q_events), default=bar_ticks)
    total_bars = max(1, (max_tick + bar_ticks - 1) // bar_ticks)
    per_bar = _partition_into_bars(q_events, bar_ticks, total_bars)

    # Estimate base key from opening section when song has multiple sections
    opening_notes = [ev[2] for bar_evs in per_bar[:8] for ev in bar_evs] or cleaned
    base_key = key_override or detect_global_key(opening_notes)
    modulations = {} if key_override else _detect_warped_bar_modulations(per_bar, base_key)

    measures: list[Measure] = []
    active_key = base_key
    for b_idx in range(total_bars):
        key_chg = modulations.get(b_idx)
        if key_chg:
            active_key = key_chg
        m_notes = _fill_measure_notes(per_bar[b_idx], bar_ticks, active_key, notation_mode)
        measures.append(
            Measure(number=b_idx + 1, total_ticks=bar_ticks, key_change=key_chg, notes=m_notes)
        )
    eff_downbeat = max(0.0, beat_grid.first_downbeat_sec - pickup_q * (60.0 / bpm))

    return ScoreDocument(
        title=title,
        key_signature=base_key,
        notation_mode=notation_mode,
        beats_per_bar=beat_grid.beats_per_bar,
        beat_unit=beat_grid.beat_unit,
        bpm=round(bpm, 1),
        first_downbeat_sec=round(eff_downbeat, 3),
        harmonica_preset=harmonica_preset,
        audio_path=audio_path,
        measures=measures,
    )

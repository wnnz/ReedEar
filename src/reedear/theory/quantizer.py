"""12-Tick beat-grid rhythm quantizer, vocal scoop cleaner, and Jianpu atom normalizer."""

from __future__ import annotations

from dataclasses import replace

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
        cloned = replace(note)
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
    min_duration_sec: float = 0.065,
    scoop_max_sec: float = 0.095,
) -> list[RawNoteEvent]:
    """Filter micro-glitches, absorb <95ms onset scoops, merge vibrato, and bridge phrase decay."""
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
                and gap <= 0.04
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
            and 0.002 < (cur.onset_sec - cleaned[-1].offset_sec) <= 0.035
            and min(cleaned[-1].duration_sec, cur.duration_sec) < 0.105
            and not cur.lyric
        ):
            cleaned[-1].offset_sec = cur.offset_sec
        elif cur.duration_sec >= min_duration_sec:
            cleaned.append(cur)
        idx += 1

    for i in range(len(cleaned) - 1):
        gap = cleaned[i + 1].onset_sec - cleaned[i].offset_sec
        if 0.0 < gap <= 0.115 and cleaned[i].duration_sec <= 0.90:
            cleaned[i].offset_sec = cleaned[i + 1].onset_sec
    return cleaned


def _detect_triplet_beats(q_spans: list[tuple[float, float]]) -> set[int]:
    """Strictly gate triplet grid to beats containing 3 evenly spaced triplet notes (0, 1/3, 2/3)."""
    per_beat: dict[int, list[float]] = {}
    for q0, _ in q_spans:
        b = int(max(0.0, q0))
        per_beat.setdefault(b, []).append(max(0.0, q0) - b)
    return {
        b
        for b, fracs in per_beat.items()
        if len(fracs) == 3
        and any(f <= 0.11 for f in fracs)
        and any(0.28 <= f <= 0.39 for f in fracs)
        and any(0.61 <= f <= 0.72 for f in fracs)
    }


def _quarters_to_abs_tick(quarters: float, triplet_beats: set[int], allow_16th: bool) -> int:
    clamped = max(0.0, quarters)
    whole_q = int(clamped)
    raw_tick = (clamped - whole_q) * TICKS_PER_QUARTER
    if whole_q in triplet_beats:
        grid: tuple[int, ...] = (0, 4, 8, 12)
    else:
        grid = (0, 3, 6, 9, 12) if allow_16th else (0, 6, 12)
    return whole_q * TICKS_PER_QUARTER + min(grid, key=lambda g: abs(raw_tick - g))


def _decompose_ticks(
    start_tick: int, dur_ticks: int, bar_ticks: int, max_atom: int = 48
) -> list[tuple[int, int]]:
    """Split arbitrary tick span within a measure into valid Jianpu rhythmic atoms."""
    atoms: list[tuple[int, int]] = []
    cur, rem = start_tick, min(dur_ticks, bar_ticks - start_tick)
    while rem > 0:
        beat_rem = TICKS_PER_QUARTER - (cur % TICKS_PER_QUARTER)
        chosen = 0
        if cur % TICKS_PER_QUARTER == 0:
            for cand in _STANDARD_ATOMS:
                if cand <= min(rem, max_atom) and (cand != 18 or cur + 18 <= bar_ticks):
                    chosen = cand
                    break
        else:
            for cand in (9, 6, 4, 3):
                if cand <= min(rem, beat_rem):
                    chosen = cand
                    break
        chosen = chosen or (min(rem, beat_rem) if beat_rem > 0 else rem)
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
            for r_st, r_dur in _decompose_ticks(cursor, st - cursor, bar_ticks, max_atom=12):
                out.append(ScoreNote(midi_pitch=None, degree=0, start_tick=r_st, duration_ticks=r_dur))
            cursor = st
        actual_dur = min(dur, bar_ticks - cursor)
        if actual_dur <= 0:
            continue
        deg, acc, oct_s = midi_to_jianpu(raw.pitch_midi, active_key, notation_mode)
        pieces = _decompose_ticks(cursor, actual_dur, bar_ticks)
        for idx, (p_st, p_dur) in enumerate(pieces):
            t_prev, t_next = (tie_in if idx == 0 else True), (tie_out if idx == len(pieces) - 1 else True)
            lyr = raw.lyric if (idx == 0 and not tie_in) else ""
            out.append(
                ScoreNote(
                    midi_pitch=raw.pitch_midi, degree=deg, accidental=acc, octave_shift=oct_s,
                    start_tick=p_st, duration_ticks=p_dur, tied_from_prev=t_prev,
                    tied_to_next=t_next, is_triplet=(p_dur == 4), lyric=lyr, source_stem=raw.source_stem,
                )
            )
        cursor += actual_dur

    if cursor < bar_ticks:
        for r_st, r_dur in _decompose_ticks(cursor, bar_ticks - cursor, bar_ticks, max_atom=12):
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
            cur, first_seg = seg_end, False
    return per_bar


def _snap_events_to_ticks(
    cleaned: list[RawNoteEvent],
    beat_grid: BeatGrid,
    pickup_shift_q: float,
) -> list[tuple[int, int, RawNoteEvent]]:
    from reedear.theory.beat_warp import sec_to_warped_quarters

    q_spans = [
        (
            sec_to_warped_quarters(n.onset_sec, beat_grid, pickup_shift_q),
            sec_to_warped_quarters(n.offset_sec, beat_grid, pickup_shift_q),
        )
        for n in cleaned
    ]
    tri_beats = _detect_triplet_beats(q_spans)
    # Only enable 16th-note (3/9 tick) snapping on genuine rapid 16th runs, preventing rubato tie clutter
    is_16th = [
        (q1 - q0) < 0.36
        and (
            (i > 0 and (q0 - q_spans[i - 1][0]) < 0.36)
            or (i + 1 < len(q_spans) and (q_spans[i + 1][0] - q0) < 0.36)
        )
        for i, (q0, q1) in enumerate(q_spans)
    ]

    q_events: list[tuple[int, int, RawNoteEvent]] = []
    for idx, ((q0, q1), n) in enumerate(zip(q_spans, cleaned, strict=False)):
        allow_on = is_16th[idx] or (idx > 0 and is_16th[idx - 1])
        allow_off = is_16th[idx] or (idx + 1 < len(is_16th) and is_16th[idx + 1])
        t0 = _quarters_to_abs_tick(q0, tri_beats, allow_on)
        t1 = _quarters_to_abs_tick(q1, tri_beats, allow_off)
        min_step = 4 if (t0 // TICKS_PER_QUARTER) in tri_beats else (3 if is_16th[idx] else 6)
        dur = max(min_step, t1 - t0)
        # Trim acoustic reverb tail on short off-beat eighths to avoid spurious across-beat ties
        if min_step == 6 and (t0 % TICKS_PER_QUARTER) == 6 and dur == 12 and (q1 - q0) < 1.15:
            dur = 6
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
    window_bars: int = 8,
) -> dict[int, str]:
    total_bars = len(per_bar)
    if total_bars < window_bars * 2:
        return {}
    synth = [
        RawNoteEvent(raw.pitch_midi, b_idx + st / 48.0, b_idx + (st + dur) / 48.0)
        for b_idx, bar_evs in enumerate(per_bar)
        for st, dur, raw, _, _ in bar_evs
    ]
    return detect_section_modulations(synth, 1.0, total_bars, base_key, window_bars=window_bars)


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
    from reedear.theory.beat_warp import compute_pickup_shift_quarters, fit_score_timeline

    cleaned = clean_raw_notes(raw_notes)
    bpm = max(30.0, min(260.0, beat_grid.bpm))
    bar_ticks = bar_total_ticks(beat_grid.beats_per_bar, beat_grid.beat_unit)
    pickup_q = compute_pickup_shift_quarters(cleaned, beat_grid)
    q_events = _snap_events_to_ticks(cleaned, beat_grid, pickup_q)
    total_bars = max(1, (max((t0 + d for t0, d, _ in q_events), default=bar_ticks) + bar_ticks - 1) // bar_ticks)
    per_bar = _partition_into_bars(q_events, bar_ticks, total_bars)

    key_pool = cleaned[: max(48, int(len(cleaned) * 0.75))]
    base_key = key_override or detect_global_key(key_pool)
    modulations = {} if key_override else _detect_warped_bar_modulations(per_bar, base_key)

    measures: list[Measure] = []
    active_key = base_key
    for b_idx in range(total_bars):
        if key_chg := modulations.get(b_idx):
            active_key = key_chg
        m_notes = _fill_measure_notes(per_bar[b_idx], bar_ticks, active_key, notation_mode)
        measures.append(Measure(b_idx + 1, bar_ticks, key_chg, m_notes))
    fitted_bpm, eff_downbeat = fit_score_timeline(q_events, beat_grid, bpm, pickup_q)

    return ScoreDocument(
        title=title, key_signature=base_key, notation_mode=notation_mode,
        beats_per_bar=beat_grid.beats_per_bar, beat_unit=beat_grid.beat_unit,
        bpm=fitted_bpm, first_downbeat_sec=eff_downbeat,
        harmonica_preset=harmonica_preset, audio_path=audio_path, measures=measures,
    )

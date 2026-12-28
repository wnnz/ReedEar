"""Pedal-aware Viterbi Skyline main/sub-melody separator and ensemble voice fusion."""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from reedear.models.raw import RawNoteEvent


def _raw_onset_clusters(
    notes: list[RawNoteEvent],
    window_sec: float = 0.045,
) -> list[list[RawNoteEvent]]:
    valid = sorted(
        (n for n in notes if n.duration_sec >= 0.03 and 24 <= n.pitch_midi <= 105),
        key=lambda n: (n.onset_sec, -n.pitch_midi),
    )
    if not valid:
        return []
    clusters: list[list[RawNoteEvent]] = [[valid[0]]]
    for note in valid[1:]:
        if note.onset_sec - clusters[-1][0].onset_sec <= window_sec:
            clusters[-1].append(note)
        else:
            clusters.append([note])
    return clusters


def _prune_cluster_overtones(cluster: list[RawNoteEvent]) -> list[RawNoteEvent]:
    """Suppress weaker/shorter +12/+19/+24 harmonic overtone ghosts above a fundamental."""
    if len(cluster) < 2:
        return cluster
    kept: list[RawNoteEvent] = []
    for cand in cluster:
        is_ghost = False
        for low in cluster:
            diff = cand.pitch_midi - low.pitch_midi
            if low.pitch_midi >= 58 and diff in (12, 19, 24):
                weaker_and_shorter = (
                    cand.velocity < low.velocity * 0.88
                    and cand.duration_sec < low.duration_sec * 0.65
                )
                ultrahigh = cand.pitch_midi >= 93 and cand.velocity < low.velocity
                if weaker_and_shorter or ultrahigh:
                    is_ghost = True
                    break
        if not is_ghost:
            kept.append(cand)
    return kept or cluster


def cluster_simultaneous_notes(
    notes: list[RawNoteEvent],
    window_sec: float = 0.045,
    pure_lead: bool = False,
) -> list[list[RawNoteEvent]]:
    """Group chord attacks; when `pure_lead=True`, also suppress inner sub-melody pulses under held leads."""
    raw_clusters = [_prune_cluster_overtones(c) for c in _raw_onset_clusters(notes, window_sec)]
    if len(raw_clusters) < 4:
        return raw_clusters

    all_pitches = [n.pitch_midi for c in raw_clusters for n in c]
    if (max(all_pitches) - min(all_pitches)) < (10 if pure_lead else 16):
        return raw_clusters

    cluster_meta = [
        (c[0].onset_sec, max(n.pitch_midi for n in c), max(n.velocity for n in c))
        for c in raw_clusters
    ]
    filtered: list[list[RawNoteEvent]] = []
    active_lead: RawNoteEvent | None = None

    for cluster in raw_clusters:
        t0 = cluster[0].onset_sec
        local_vels = [v for t, _, v in cluster_meta if abs(t - t0) <= 3.2]
        lead_vel = float(np.percentile(local_vels, 85)) if local_vels else 85.0
        local_tops = [p for t, p, v in cluster_meta if abs(t - t0) <= 2.8 and v >= lead_vel * 0.72]
        lead_reg = float(np.percentile(local_tops, 75)) if local_tops else 72.0

        c_kept = [
            n for n in cluster if not (lead_reg >= 64.0 and n.pitch_midi < min(55.0, lead_reg - 14.0))
        ]
        if not c_kept:
            continue

        top_n = max(c_kept, key=lambda n: (n.pitch_midi, n.velocity))
        ring_cap = 1.65 if pure_lead else 0.95
        lead_ring_end = min(active_lead.offset_sec, active_lead.onset_sec + ring_cap) if active_lead else 0.0
        if active_lead is not None and lead_ring_end > t0 + 0.06:
            if pure_lead:
                if (
                    top_n.pitch_midi <= active_lead.pitch_midi - 5
                    and top_n.velocity < max(lead_vel * 0.85, active_lead.velocity * 0.93)
                ):
                    continue
            elif (
                top_n.pitch_midi <= active_lead.pitch_midi - 10
                and top_n.pitch_midi < min(63.0, lead_reg - 9.0)
                and top_n.velocity < max(60.0, lead_vel * 0.68)
            ):
                continue

        filtered.append(c_kept)
        if top_n.velocity >= lead_vel * 0.72 or active_lead is None or t0 >= lead_ring_end:
            active_lead = top_n

    return filtered or raw_clusters


def _emission_score(cand: RawNoteEvent, cluster_top: int) -> float:
    pitch_rank_bonus = -0.52 * max(0, cluster_top - cand.pitch_midi)
    register_bonus = 0.16 * max(0, min(32, cand.pitch_midi - 55))
    vel_bonus = (cand.velocity / 127.0) * 3.0
    dur_bonus = min(1.2, cand.duration_sec * 1.4)
    ornament_penalty = 6.5 if (cand.pitch_midi >= 94 and cand.duration_sec < 0.16 and cand.velocity < 78) else 0.0
    return pitch_rank_bonus + register_bonus + vel_bonus + dur_bonus - ornament_penalty


def _transition_score(prev: RawNoteEvent, curr: RawNoteEvent) -> float:
    interval = abs(curr.pitch_midi - prev.pitch_midi)
    if max(0.0, curr.onset_sec - prev.offset_sec) > 1.2:
        return -0.06 * max(0, interval - 12)
    penalty = 0.16 * interval + (0.50 * (interval - 12) if interval > 12 else 0.0)
    if interval > 12 and curr.duration_sec < 0.22 and curr.velocity < prev.velocity * 0.88:
        penalty += 4.5
    return -penalty


def _truncate_pedal_overlaps(selected: list[RawNoteEvent]) -> list[RawNoteEvent]:
    if not selected:
        return []
    out: list[RawNoteEvent] = []
    for note in selected:
        if out:
            prev = out[-1]
            prev.offset_sec = min(prev.offset_sec, note.onset_sec)
            if prev.duration_sec < 0.03:
                out[-1] = note
                continue
        out.append(note)
    return out


def extract_skyline_melody(
    polyphonic_notes: list[RawNoteEvent],
    stem_label: str = "piano",
    pure_lead: bool = False,
) -> list[RawNoteEvent]:
    """Extract monophonic top melody via Viterbi DP (`pure_lead=True` isolates main lead from sub-melody)."""
    clusters = cluster_simultaneous_notes(polyphonic_notes, pure_lead=pure_lead)
    if not clusters:
        return []

    dp_scores: list[list[float]] = []
    backptrs: list[list[int]] = []
    first_top = max(n.pitch_midi for n in clusters[0])
    dp_scores.append([_emission_score(n, first_top) for n in clusters[0]])
    backptrs.append([-1] * len(clusters[0]))

    for t in range(1, len(clusters)):
        cur_cluster, prev_cluster = clusters[t], clusters[t - 1]
        cur_top = max(n.pitch_midi for n in cur_cluster)
        cur_dp, cur_bp = [], []
        for cand in cur_cluster:
            em = _emission_score(cand, cur_top)
            best_prev_idx, best_val = 0, -1e12
            for p_idx, prev_note in enumerate(prev_cluster):
                val = dp_scores[t - 1][p_idx] + _transition_score(prev_note, cand) + em
                if val > best_val:
                    best_val, best_prev_idx = val, p_idx
            cur_dp.append(best_val)
            cur_bp.append(best_prev_idx)
        dp_scores.append(cur_dp)
        backptrs.append(cur_bp)

    idx = max(range(len(clusters[-1])), key=lambda i: dp_scores[-1][i])
    selected: list[RawNoteEvent] = []
    for t in range(len(clusters) - 1, -1, -1):
        c = clusters[t][idx]
        selected.append(
            RawNoteEvent(c.pitch_midi, c.onset_sec, c.offset_sec, c.velocity, c.confidence, stem_label, c.lyric)
        )
        idx = backptrs[t][idx]
    selected.reverse()
    return _truncate_pedal_overlaps(selected)


def extract_sub_melody(
    polyphonic_notes: list[RawNoteEvent],
    lead_notes: list[RawNoteEvent],
    stem_label: str = "sub_melody",
) -> list[RawNoteEvent]:
    """Extract secondary inner counter-melody by subtracting `lead_notes` from `polyphonic_notes`."""
    if not polyphonic_notes or not lead_notes:
        return []
    residual: list[RawNoteEvent] = []
    for n in polyphonic_notes:
        if not (48 <= n.pitch_midi <= 86 and n.duration_sec >= 0.05):
            continue
        is_lead = any(
            abs(n.onset_sec - ln.onset_sec) <= 0.055 and n.pitch_midi >= ln.pitch_midi
            for ln in lead_notes
        )
        if not is_lead:
            residual.append(n)
    if len(residual) < max(4, len(lead_notes) // 6):
        return []
    return extract_skyline_melody(residual, stem_label=stem_label, pure_lead=False)


def _split_long_holds_with_countermelody(
    primary: list[RawNoteEvent],
    secondary: list[RawNoteEvent],
    hold_split_sec: float,
) -> list[RawNoteEvent]:
    if hold_split_sec <= 0.0:
        return [replace(p) for p in primary]
    out: list[RawNoteEvent] = []
    for p_note in primary:
        if p_note.duration_sec < hold_split_sec:
            out.append(replace(p_note))
            continue
        moving = [
            replace(s)
            for s in secondary
            if (p_note.onset_sec + 0.24) <= s.onset_sec <= (p_note.offset_sec - 0.12)
            and s.duration_sec >= 0.08
        ]
        if len(moving) >= 2:
            head = replace(p_note, offset_sec=moving[0].onset_sec)
            if head.duration_sec >= 0.08:
                out.append(head)
            for m_n in moving:
                m_n.offset_sec = min(m_n.offset_sec, p_note.offset_sec)
                if m_n.duration_sec >= 0.06:
                    out.append(m_n)
        else:
            out.append(replace(p_note))
    return out


def merge_lead_and_accompaniment(
    lead_notes: list[RawNoteEvent],
    accomp_melody: list[RawNoteEvent],
    min_gap_sec: float = 0.35,
    total_duration_sec: float | None = None,
    hold_split_sec: float = 0.95,
) -> list[RawNoteEvent]:
    """Fuse lead and secondary melodies (`hold_split_sec=0, min_gap_sec=1.8` keeps pure lead + empty-bar intro/bridge)."""
    if not lead_notes:
        return [replace(n) for n in accomp_melody]
    if not accomp_melody:
        return [replace(n) for n in lead_notes]

    sec_sorted = sorted(accomp_melody, key=lambda n: n.onset_sec)
    lead_sorted = _split_long_holds_with_countermelody(
        sorted(lead_notes, key=lambda n: n.onset_sec), sec_sorted, hold_split_sec
    )
    gaps: list[tuple[float, float]] = []
    if lead_sorted[0].onset_sec >= min_gap_sec:
        gaps.append((0.0, lead_sorted[0].onset_sec))
    for i in range(len(lead_sorted) - 1):
        g0, g1 = lead_sorted[i].offset_sec, lead_sorted[i + 1].onset_sec
        if g1 - g0 >= min_gap_sec:
            gaps.append((g0, g1))
    end_cap = total_duration_sec or max(n.offset_sec for n in sec_sorted)
    if end_cap - lead_sorted[-1].offset_sec >= min_gap_sec:
        gaps.append((lead_sorted[-1].offset_sec, end_cap))

    merged = list(lead_sorted)
    for n in sec_sorted:
        for g0, g1 in gaps:
            ov0, ov1 = max(g0, n.onset_sec), min(g1, n.offset_sec)
            if ov1 - ov0 >= max(0.08, min(0.18, n.duration_sec * 0.55)):
                merged.append(replace(n, onset_sec=ov0, offset_sec=ov1))
                break
    return sorted(merged, key=lambda x: x.onset_sec)

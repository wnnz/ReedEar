"""Viterbi Skyline top-melody extractor for anime piano solos and violin+piano ensembles."""

from __future__ import annotations

from reedear.models.raw import RawNoteEvent


def cluster_simultaneous_notes(
    notes: list[RawNoteEvent],
    window_sec: float = 0.038,
) -> list[list[RawNoteEvent]]:
    """Group polyphonic notes whose onsets fall within a narrow chord cluster window."""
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


def _emission_score(cand: RawNoteEvent, cluster_top: int) -> float:
    """Reward upper-register melody voice, strong velocity, and sustained duration."""
    pitch_rank_bonus = -0.55 * max(0, cluster_top - cand.pitch_midi)
    register_bonus = 0.18 * max(0, min(36, cand.pitch_midi - 55))
    vel_bonus = (cand.velocity / 127.0) * 2.2
    dur_bonus = min(1.5, cand.duration_sec * 1.8)
    # Penalize ultra-high weak short wind-chime arpeggio notes above C7 (96)
    ornament_penalty = 0.0
    if cand.pitch_midi >= 93 and cand.duration_sec < 0.16 and cand.velocity < 78:
        ornament_penalty = 6.5
    return pitch_rank_bonus + register_bonus + vel_bonus + dur_bonus - ornament_penalty


def _transition_score(prev: RawNoteEvent, curr: RawNoteEvent) -> float:
    """Penalize erratic multi-octave jumps to brief ornamental inner/upper notes."""
    interval = abs(curr.pitch_midi - prev.pitch_midi)
    gap = max(0.0, curr.onset_sec - prev.offset_sec)
    if gap > 1.2:
        # New phrase after a breath rest allows wider interval resets
        return -0.08 * max(0, interval - 12)
    penalty = 0.14 * interval
    if interval > 12:
        penalty += 0.55 * (interval - 12)
        if curr.duration_sec < 0.18 and curr.velocity < prev.velocity * 0.85:
            penalty += 5.0
    return -penalty


def extract_skyline_melody(
    polyphonic_notes: list[RawNoteEvent],
    stem_label: str = "piano",
) -> list[RawNoteEvent]:
    """Extract main monophonic melody from polyphonic piano/ensemble notes via Viterbi DP."""
    clusters = cluster_simultaneous_notes(polyphonic_notes)
    if not clusters:
        return []

    dp_scores: list[list[float]] = []
    backptrs: list[list[int]] = []

    first_top = max(n.pitch_midi for n in clusters[0])
    dp_scores.append([_emission_score(n, first_top) for n in clusters[0]])
    backptrs.append([-1] * len(clusters[0]))

    for t in range(1, len(clusters)):
        cur_cluster = clusters[t]
        prev_cluster = clusters[t - 1]
        cur_top = max(n.pitch_midi for n in cur_cluster)
        cur_dp: list[float] = []
        cur_bp: list[int] = []
        for cand in cur_cluster:
            em = _emission_score(cand, cur_top)
            best_prev_idx = 0
            best_val = -1e12
            for p_idx, prev_note in enumerate(prev_cluster):
                val = dp_scores[t - 1][p_idx] + _transition_score(prev_note, cand) + em
                if val > best_val:
                    best_val = val
                    best_prev_idx = p_idx
            cur_dp.append(best_val)
            cur_bp.append(best_prev_idx)
        dp_scores.append(cur_dp)
        backptrs.append(cur_bp)

    # Backtrack optimal melody path
    idx = max(range(len(clusters[-1])), key=lambda i: dp_scores[-1][i])
    selected: list[RawNoteEvent] = []
    for t in range(len(clusters) - 1, -1, -1):
        chosen = clusters[t][idx]
        selected.append(
            RawNoteEvent(
                pitch_midi=chosen.pitch_midi,
                onset_sec=chosen.onset_sec,
                offset_sec=chosen.offset_sec,
                velocity=chosen.velocity,
                confidence=chosen.confidence,
                source_stem=stem_label,
                lyric=chosen.lyric,
            )
        )
        idx = backptrs[t][idx]
    selected.reverse()

    # Trim overlapping legato tails so melody stays clean monophonic
    for i in range(len(selected) - 1):
        selected[i].offset_sec = min(selected[i].offset_sec, selected[i + 1].onset_sec)
    return selected


def merge_lead_and_accompaniment(
    lead_notes: list[RawNoteEvent],
    accomp_melody: list[RawNoteEvent],
    min_gap_sec: float = 1.8,
    total_duration_sec: float | None = None,
) -> list[RawNoteEvent]:
    """Fill lead silences (intro / interlude / outro) seamlessly from accompaniment melody."""
    if not lead_notes:
        return list(accomp_melody)
    if not accomp_melody:
        return list(lead_notes)

    lead_sorted = sorted(lead_notes, key=lambda n: n.onset_sec)
    gaps: list[tuple[float, float]] = []
    if lead_sorted[0].onset_sec >= min_gap_sec:
        gaps.append((0.0, lead_sorted[0].onset_sec - 0.05))
    for i in range(len(lead_sorted) - 1):
        g0 = lead_sorted[i].offset_sec + 0.05
        g1 = lead_sorted[i + 1].onset_sec - 0.05
        if g1 - g0 >= min_gap_sec:
            gaps.append((g0, g1))
    end_cap = total_duration_sec or max(n.offset_sec for n in accomp_melody)
    if end_cap - lead_sorted[-1].offset_sec >= min_gap_sec:
        gaps.append((lead_sorted[-1].offset_sec + 0.05, end_cap))

    merged = list(lead_sorted)
    for n in accomp_melody:
        if any(g0 <= n.onset_sec and n.offset_sec <= g1 + 0.15 for g0, g1 in gaps):
            merged.append(n)
    return sorted(merged, key=lambda x: x.onset_sec)

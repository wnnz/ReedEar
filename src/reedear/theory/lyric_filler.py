"""CJK & Latin syllable tokenization and LRC timestamped lyric alignment for ScoreDocument."""

from __future__ import annotations

import re

from reedear.models.score import ScoreDocument

_LRC_TAG_RE = re.compile(r"\[(\d{1,2}):(\d{2})(?:[.:](\d{1,3}))?\]")
_LYRIC_TOKEN_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff]|[A-Za-z0-9]+(?:'[A-Za-z]+)?")


def tokenize_lyrics_text(text: str) -> list[str]:
    """Split CJK characters (1 char/note) and Latin/hyphenated syllables into note tokens."""
    clean = _LRC_TAG_RE.sub(" ", text)
    tokens: list[str] = []
    for part in clean.replace("-", " ").splitlines():
        if re.match(r"^\s*\[(ti|ar|al|by|offset):", part, flags=re.IGNORECASE):
            continue
        tokens.extend(_LYRIC_TOKEN_RE.findall(part))
    return tokens


def parse_lrc_lines(text: str) -> list[tuple[float, list[str]]]:
    """Extract timestamped (seconds, tokens) lines from an LRC string if present."""
    timed: list[tuple[float, list[str]]] = []
    for line in text.splitlines():
        matches = list(_LRC_TAG_RE.finditer(line))
        if not matches:
            continue
        body = _LRC_TAG_RE.sub("", line).strip()
        toks = tokenize_lyrics_text(body)
        if not toks:
            continue
        for m in matches:
            mins = int(m.group(1))
            secs = int(m.group(2))
            frac_s = m.group(3) or "0"
            frac = int(frac_s) / (1000.0 if len(frac_s) == 3 else 100.0)
            timed.append((mins * 60.0 + secs + frac, toks))
    return sorted(timed, key=lambda x: x[0])


def fill_bulk_lyrics(
    doc: ScoreDocument,
    text_or_lrc: str,
    start_note_id: str | None = None,
) -> int:
    """Fill lyrics into singable notes (skipping rests & tied continuations) from text or LRC."""
    singable = [
        (m_idx, n)
        for m_idx, n in doc.all_notes()
        if not n.is_rest and not n.tied_from_prev
    ]
    if not singable:
        return 0

    lrc_lines = parse_lrc_lines(text_or_lrc)
    if lrc_lines and start_note_id is None:
        filled = 0
        cursor = 0
        for line_sec, toks in lrc_lines:
            while cursor < len(singable):
                m_i, cand = singable[cursor]
                if doc.tick_to_seconds(m_i, cand.start_tick) >= line_sec - 0.35:
                    break
                cursor += 1
            for tok in toks:
                if cursor >= len(singable):
                    break
                singable[cursor][1].lyric = tok
                cursor += 1
                filled += 1
        return filled

    tokens = tokenize_lyrics_text(text_or_lrc)
    if not tokens:
        return 0
    start_idx = 0
    if start_note_id:
        for i, (_, n) in enumerate(singable):
            if n.note_id == start_note_id:
                start_idx = i
                break
    filled = 0
    for offset, tok in enumerate(tokens):
        target_i = start_idx + offset
        if target_i >= len(singable):
            break
        singable[target_i][1].lyric = tok
        filled += 1
    return filled

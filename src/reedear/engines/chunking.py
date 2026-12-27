"""CancelToken and sliding-window chunked inference for long audio tracks."""

from __future__ import annotations

import threading

import numpy as np

from reedear.engines.base import BaseTranscriber, ProgressCallback, release_gpu_memory
from reedear.engines.beat_tracker import estimate_beat_grid
from reedear.models.raw import RawNoteEvent, RawTranscriptionResult, TranscribeOptions


class TranscriptionCancelledError(RuntimeError):
    """Raised when the user cancels an active transcription or model download."""


class CancelToken:
    """Thread-safe cancellation token shared between UI controls and background workers."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def is_cancelled(self) -> bool:
        return self._event.is_set()

    def check(self) -> None:
        if self._event.is_set():
            raise TranscriptionCancelledError("Transcription cancelled by user")


def _shift_and_clip_notes(
    notes: list[RawNoteEvent],
    offset_sec: float,
    keep_start: float,
    keep_end: float,
) -> list[RawNoteEvent]:
    shifted: list[RawNoteEvent] = []
    for n in notes:
        on_s = n.onset_sec + offset_sec
        off_s = n.offset_sec + offset_sec
        mid = 0.5 * (on_s + off_s)
        if keep_start <= mid < keep_end:
            shifted.append(
                RawNoteEvent(
                    pitch_midi=n.pitch_midi,
                    onset_sec=max(keep_start, on_s),
                    offset_sec=min(keep_end + 0.5, off_s),
                    velocity=n.velocity,
                    confidence=n.confidence,
                    source_stem=n.source_stem,
                    lyric=n.lyric,
                )
            )
    return shifted


def _run_chunk_loop(
    engine: BaseTranscriber,
    audio_stereo: np.ndarray,
    sr: int,
    options: TranscribeOptions,
    progress_cb: ProgressCallback | None,
    tok: CancelToken,
    chunk_sec: float,
    overlap_sec: float,
) -> tuple[list[RawNoteEvent], dict[str, list[RawNoteEvent]]]:
    total_sec = len(audio_stereo) / float(max(1, sr))
    step_sec = max(1.0, chunk_sec - overlap_sec)
    starts: list[float] = []
    cur = 0.0
    while cur < total_sec - 0.5:
        starts.append(cur)
        if cur + chunk_sec >= total_sec:
            break
        cur += step_sec
    merged_notes: list[RawNoteEvent] = []
    merged_stems: dict[str, list[RawNoteEvent]] = {}
    n_c = max(1, len(starts))

    for idx, st_sec in enumerate(starts):
        tok.check()
        sub = audio_stereo[int(st_sec * sr) : int(min(total_sec, st_sec + chunk_sec) * sr)]
        bp, sp = 0.10 + 0.85 * (idx / n_c), 0.85 / n_c

        def _cb(f: float, m: str, b: float = bp, s: float = sp, ci: int = idx) -> None:
            tok.check()
            if progress_cb:
                progress_cb(b + f * s, f"[{ci + 1}/{n_c}] {m}")

        sub_res = engine.transcribe(sub, sr, options, progress_cb=_cb)
        kl = 0.0 if idx == 0 else st_sec + overlap_sec * 0.5
        kr = total_sec + 1.0 if idx == n_c - 1 else (st_sec + chunk_sec - overlap_sec * 0.5)
        merged_notes.extend(_shift_and_clip_notes(sub_res.notes, st_sec, kl, kr))
        for s_name, s_notes in sub_res.stem_candidates.items():
            merged_stems.setdefault(s_name, []).extend(_shift_and_clip_notes(s_notes, st_sec, kl, kr))
        release_gpu_memory()
    return merged_notes, merged_stems


def run_chunked_transcription(
    engine: BaseTranscriber,
    audio_stereo: np.ndarray,
    sr: int,
    options: TranscribeOptions,
    progress_cb: ProgressCallback | None = None,
    cancel_token: CancelToken | None = None,
    chunk_sec: float = 45.0,
    overlap_sec: float = 3.0,
    threshold_sec: float = 75.0,
) -> RawTranscriptionResult:
    """Run engine directly on short songs or via VRAM-bounded overlapping chunks on long songs."""
    tok = cancel_token or CancelToken()
    tok.check()
    total_sec = len(audio_stereo) / float(max(1, sr))
    if total_sec <= threshold_sec:
        def _wrapped(frac: float, msg: str) -> None:
            tok.check()
            if progress_cb:
                progress_cb(frac, msg)

        res = engine.transcribe(audio_stereo, sr, options, progress_cb=_wrapped)
        tok.check()
        return res

    if progress_cb:
        progress_cb(0.06, "Analyzing global tempo & beat grid")
    global_grid = estimate_beat_grid(audio_stereo, sr, options)
    notes, stems = _run_chunk_loop(
        engine, audio_stereo, sr, options, progress_cb, tok, chunk_sec, overlap_sec
    )
    tok.check()
    return RawTranscriptionResult(notes=notes, beat_grid=global_grid, stem_candidates=stems)

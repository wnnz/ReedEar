"""Sample-accurate dual-track audio mixer (Original Song + Harmonica Sheet Synth)."""

from __future__ import annotations

import logging
import threading
import time

import numpy as np

from reedear.audio.synth import synthesize_single_note

logger = logging.getLogger(__name__)


class DualTrackPlayer:
    """Mixes original audio and synthesized harmonica track with speed & volume controls."""

    def __init__(self, sr: int = 44100) -> None:
        self.sr = sr
        self._lock = threading.Lock()
        self._orig: np.ndarray | None = None
        self._synth: np.ndarray | None = None
        self._total_frames: int = 0
        self._cursor: float = 0.0
        self._playing: bool = False
        self.orig_volume: float = 0.70
        self.synth_volume: float = 0.90
        self.speed: float = 1.0
        self._stream: object | None = None
        self._wall_anchor: float = 0.0
        self._cursor_anchor: float = 0.0
        self._headless_fallback: bool = False

    def set_tracks(
        self,
        original: np.ndarray | None,
        synthesized: np.ndarray | None,
    ) -> None:
        with self._lock:
            self._orig = original
            self._synth = synthesized
            len_o = len(original) if original is not None else 0
            len_s = len(synthesized) if synthesized is not None else 0
            self._total_frames = max(len_o, len_s)
            self._cursor = min(self._cursor, float(self._total_frames))

    @property
    def duration_sec(self) -> float:
        return self._total_frames / float(self.sr) if self._total_frames > 0 else 0.0

    @property
    def is_playing(self) -> bool:
        if self._headless_fallback and self._playing and self.current_time_sec >= self.duration_sec:
            self._playing = False
        return self._playing

    @property
    def current_time_sec(self) -> float:
        if self._headless_fallback and self._playing:
            elapsed = (time.monotonic() - self._wall_anchor) * self.speed
            return min(self.duration_sec, self._cursor_anchor + elapsed)
        with self._lock:
            return min(self.duration_sec, self._cursor / float(self.sr))

    def seek(self, time_sec: float) -> None:
        clamped = max(0.0, min(self.duration_sec, time_sec))
        with self._lock:
            self._cursor = clamped * self.sr
            self._cursor_anchor = clamped
            self._wall_anchor = time.monotonic()

    def _audio_callback(
        self, outdata: np.ndarray, frames: int, _time_info: object, _status: object
    ) -> None:
        with self._lock:
            if not self._playing or self._total_frames == 0:
                outdata.fill(0.0)
                return
            step = max(0.25, min(2.0, self.speed))
            positions = self._cursor + np.arange(frames, dtype=np.float64) * step
            idx = positions.astype(np.int64)
            valid = idx < self._total_frames
            mix = np.zeros((frames, 2), dtype=np.float32)

            if self._orig is not None and self.orig_volume > 0.001:
                o_valid = valid & (idx < len(self._orig))
                if np.any(o_valid):
                    mix[o_valid] += self._orig[idx[o_valid]] * self.orig_volume

            if self._synth is not None and self.synth_volume > 0.001:
                s_valid = valid & (idx < len(self._synth))
                if np.any(s_valid):
                    mix[s_valid] += self._synth[idx[s_valid]] * self.synth_volume

            np.clip(mix, -0.98, 0.98, out=outdata)
            self._cursor += frames * step
            if self._cursor >= self._total_frames:
                self._cursor = float(self._total_frames)
                self._playing = False

    def play(self) -> None:
        if self._total_frames == 0:
            return
        if self.current_time_sec >= self.duration_sec - 0.05:
            self.seek(0.0)
        with self._lock:
            self._playing = True
            self._cursor_anchor = self._cursor / float(self.sr)
            self._wall_anchor = time.monotonic()
        if self._stream is None and not self._headless_fallback:
            try:
                import sounddevice as sd

                stream = sd.OutputStream(
                    samplerate=self.sr,
                    channels=2,
                    dtype="float32",
                    blocksize=1024,
                    callback=self._audio_callback,
                )
                stream.start()
                self._stream = stream
            except Exception as exc:  # noqa: BLE001
                logger.debug("Falling back to headless timer clock: %s", exc)
                self._headless_fallback = True

    def pause(self) -> None:
        cur = self.current_time_sec
        with self._lock:
            self._playing = False
            self._cursor = cur * self.sr

    def stop(self) -> None:
        with self._lock:
            self._playing = False
            self._cursor = 0.0
            self._cursor_anchor = 0.0

    def preview_note(self, midi_pitch: int) -> None:
        """Play a short audition tone when clicking or editing a note."""
        if self._headless_fallback:
            return
        try:
            import sounddevice as sd

            clip = synthesize_single_note(midi_pitch, dur_sec=0.22, sr=self.sr)
            sd.play(clip, samplerate=self.sr, blocking=False)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Note audition unavailable (headless audio): %s", exc)
            self._headless_fallback = True

    def close(self) -> None:
        self.stop()
        if self._stream is not None:
            try:
                self._stream.stop()  # type: ignore[attr-defined]
                self._stream.close()  # type: ignore[attr-defined]
            except Exception as exc:  # noqa: BLE001
                logger.debug("Audio stream close warning: %s", exc)
            self._stream = None

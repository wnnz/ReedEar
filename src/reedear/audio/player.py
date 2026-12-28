"""Sample-accurate dual-track audio mixer with pitch-preserving speed, AB loop, and metronome."""

from __future__ import annotations

import logging
import os
import sys
import threading
import time

import numpy as np

from reedear.audio.instruments import DEFAULT_INSTRUMENT_ID
from reedear.audio.synth import synthesize_single_note
from reedear.audio.time_stretch import render_metronome_track, stretch_stereo_pitch_preserving

logger = logging.getLogger(__name__)


class DualTrackPlayer:
    """Mixes original audio, harmonica synth, and metronome with pitch-locked speed & AB loop."""

    def __init__(self, sr: int = 44100) -> None:
        self.sr = sr
        self._lock = threading.Lock()
        self._orig_base: np.ndarray | None = None
        self._synth_base: np.ndarray | None = None
        self._metro_base: np.ndarray | None = None
        self._cache: dict[float, tuple[np.ndarray | None, np.ndarray | None]] = {}
        self._active_orig: np.ndarray | None = None
        self._active_synth: np.ndarray | None = None
        self._base_frames: int = 0
        self._active_frames: int = 0
        self._cursor: float = 0.0
        self._playing: bool = False
        self.orig_volume: float = 0.70
        self.synth_volume: float = 0.90
        self.instrument_id: str = DEFAULT_INSTRUMENT_ID
        self.soundfont_path: str = ""
        self.harmonica_preset: str = "chromatic_12"
        self.metronome_enabled: bool = False
        self.metronome_volume: float = 0.55
        self._speed: float = 1.0
        self._ab_loop: tuple[float, float] | None = None
        self._metro_meta: tuple[float, int, int, float] = (96.0, 4, 4, 0.0)
        self._stream: object | None = None
        self._wall_anchor: float = 0.0
        self._cursor_anchor_sec: float = 0.0
        self._headless_fallback: bool = bool(
            os.environ.get("QT_QPA_PLATFORM") == "offscreen"
            or "PYTEST_CURRENT_TEST" in os.environ
            or "pytest" in sys.modules
        )

    def configure_metronome_grid(
        self, bpm: float, beats_per_bar: int, beat_unit: int, first_downbeat_sec: float
    ) -> None:
        meta = (bpm, beats_per_bar, beat_unit, first_downbeat_sec)
        with self._lock:
            self._metro_meta = meta
            if self._base_frames > 0:
                self._metro_base = render_metronome_track(self._base_frames, self.sr, *meta)

    def set_tracks(
        self,
        original: np.ndarray | None,
        synthesized: np.ndarray | None,
    ) -> None:
        cur_sec = self.current_time_sec
        bpm, bpb, bu, fdb = self._metro_meta
        len_o = len(original) if original is not None else 0
        len_s = len(synthesized) if synthesized is not None else 0
        base_f = max(len_o, len_s)
        metro = render_metronome_track(base_f, self.sr, bpm, bpb, bu, fdb) if base_f > 0 else None
        spd = self._speed
        st_o = stretch_stereo_pitch_preserving(original, spd) if (original is not None and abs(spd - 1.0) >= 0.02) else original
        st_s = stretch_stereo_pitch_preserving(synthesized, spd) if (synthesized is not None and abs(spd - 1.0) >= 0.02) else synthesized

        with self._lock:
            self._orig_base = original
            self._synth_base = synthesized
            self._metro_base = metro
            self._base_frames = base_f
            self._cache = {1.0: (original, synthesized), round(spd, 2): (st_o, st_s)}
            self._apply_active_buffers_locked(st_o, st_s, min(cur_sec, self.duration_sec))

    def _apply_active_buffers_locked(
        self, st_o: np.ndarray | None, st_s: np.ndarray | None, target_orig_sec: float
    ) -> None:
        self._active_orig = st_o
        self._active_synth = st_s
        lo = len(st_o) if st_o is not None else 0
        ls = len(st_s) if st_s is not None else 0
        self._active_frames = max(lo, ls, int(self._base_frames / max(0.25, self._speed)))
        self._cursor = min(float(self._active_frames), (target_orig_sec / max(0.25, self._speed)) * self.sr)
        self._cursor_anchor_sec = target_orig_sec
        self._wall_anchor = time.monotonic()

    @property
    def speed(self) -> float:
        return self._speed

    @speed.setter
    def speed(self, new_speed: float) -> None:
        clamped = round(max(0.25, min(2.0, float(new_speed))), 2)
        if abs(clamped - self._speed) < 0.01:
            return
        cur_sec = self.current_time_sec
        cached = self._cache.get(clamped)
        if cached is None:
            st_o = stretch_stereo_pitch_preserving(self._orig_base, clamped) if self._orig_base is not None else None
            st_s = stretch_stereo_pitch_preserving(self._synth_base, clamped) if self._synth_base is not None else None
            cached = (st_o, st_s)
        with self._lock:
            self._speed = clamped
            self._cache[clamped] = cached
            self._apply_active_buffers_locked(cached[0], cached[1], cur_sec)

    @property
    def ab_loop(self) -> tuple[float, float] | None:
        return self._ab_loop

    def set_ab_loop(self, loop_range: tuple[float, float] | None) -> None:
        if loop_range is not None and loop_range[1] <= loop_range[0] + 0.08:
            loop_range = None
        with self._lock:
            self._ab_loop = loop_range
        if loop_range is not None:
            cur = self.current_time_sec
            if cur < loop_range[0] or cur >= loop_range[1]:
                self.seek(loop_range[0])

    @property
    def duration_sec(self) -> float:
        return self._base_frames / float(self.sr) if self._base_frames > 0 else 0.0

    @property
    def is_playing(self) -> bool:
        if (
            self._headless_fallback
            and self._playing
            and self._ab_loop is None
            and self.current_time_sec >= self.duration_sec
        ):
            self._playing = False
        return self._playing

    @property
    def current_time_sec(self) -> float:
        if self._headless_fallback and self._playing:
            elapsed = (time.monotonic() - self._wall_anchor) * self._speed
            raw_t = self._cursor_anchor_sec + elapsed
            if self._ab_loop is not None:
                a, b = self._ab_loop
                if raw_t >= b:
                    return a + ((raw_t - a) % max(0.05, b - a))
            return min(self.duration_sec, raw_t)
        with self._lock:
            orig_sec = (self._cursor / float(self.sr)) * self._speed
            return min(self.duration_sec, orig_sec)

    def seek(self, time_sec: float) -> None:
        clamped = max(0.0, min(self.duration_sec, time_sec))
        with self._lock:
            self._cursor = (clamped / max(0.25, self._speed)) * self.sr
            self._cursor_anchor_sec = clamped
            self._wall_anchor = time.monotonic()

    def _audio_callback(
        self, outdata: np.ndarray, frames: int, _time_info: object, _status: object
    ) -> None:
        with self._lock:
            if not self._playing or self._active_frames == 0:
                outdata.fill(0.0)
                return
            if self._ab_loop is not None:
                a_f = (self._ab_loop[0] / self._speed) * self.sr
                b_f = (self._ab_loop[1] / self._speed) * self.sr
                if self._cursor >= b_f:
                    self._cursor = a_f

            idx = (self._cursor + np.arange(frames, dtype=np.int64)).astype(np.int64)
            valid = idx < self._active_frames
            mix = np.zeros((frames, 2), dtype=np.float32)

            if self._active_orig is not None and self.orig_volume > 0.001:
                ov = valid & (idx < len(self._active_orig))
                if np.any(ov):
                    mix[ov] += self._active_orig[idx[ov]] * self.orig_volume

            if self._active_synth is not None and self.synth_volume > 0.001:
                sv = valid & (idx < len(self._active_synth))
                if np.any(sv):
                    mix[sv] += self._active_synth[idx[sv]] * self.synth_volume

            if self.metronome_enabled and self._metro_base is not None:
                m_idx = (idx * self._speed).astype(np.int64)
                mv = valid & (m_idx < len(self._metro_base))
                if np.any(mv):
                    mix[mv] += self._metro_base[m_idx[mv]] * self.metronome_volume

            np.clip(mix, -0.98, 0.98, out=outdata)
            self._cursor += frames
            if self._ab_loop is not None:
                b_f = (self._ab_loop[1] / self._speed) * self.sr
                if self._cursor >= b_f:
                    self._cursor = (self._ab_loop[0] / self._speed) * self.sr
            elif self._cursor >= self._active_frames:
                self._cursor = float(self._active_frames)
                self._playing = False

    def play(self) -> None:
        if self._base_frames == 0:
            return
        if self._ab_loop is None and self.current_time_sec >= self.duration_sec - 0.05:
            self.seek(0.0)
        with self._lock:
            self._playing = True
            self._cursor_anchor_sec = (self._cursor / float(self.sr)) * self._speed
            self._wall_anchor = time.monotonic()
        if self._stream is None and not self._headless_fallback:
            try:
                import sounddevice as sd

                stream = sd.OutputStream(
                    samplerate=self.sr, channels=2, dtype="float32", blocksize=1024, callback=self._audio_callback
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
            self._cursor = (cur / max(0.25, self._speed)) * self.sr

    def stop(self) -> None:
        target = self._ab_loop[0] if self._ab_loop is not None else 0.0
        with self._lock:
            self._playing = False
            self._cursor = (target / max(0.25, self._speed)) * self.sr
            self._cursor_anchor_sec = target

    def preview_note(self, midi_pitch: int) -> None:
        if self._headless_fallback:
            return
        try:
            import sounddevice as sd

            clip = synthesize_single_note(
                midi_pitch,
                dur_sec=0.24,
                sr=self.sr,
                instrument_id=self.instrument_id,
                soundfont_path=self.soundfont_path,
                harmonica_preset=self.harmonica_preset,
            )
            sd.play(clip, samplerate=self.sr, blocking=False)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Note audition unavailable: %s", exc)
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

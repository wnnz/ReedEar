"""General MIDI instrument catalog and zero-dependency physical/acoustic tone renderers."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.signal import butter, lfilter

DEFAULT_INSTRUMENT_ID = "harmonica"


@dataclass(frozen=True)
class MidiInstrumentSpec:
    """Descriptor mapping an instrument identifier to General MIDI program and i18n key."""

    instrument_id: str
    gm_program: int
    i18n_key: str
    track_name: str


MIDI_INSTRUMENTS: tuple[MidiInstrumentSpec, ...] = (
    MidiInstrumentSpec("harmonica", 22, "instrument.harmonica", "ReedEar Harmonica"),
    MidiInstrumentSpec("piano", 0, "instrument.piano", "ReedEar Piano"),
    MidiInstrumentSpec("violin", 40, "instrument.violin", "ReedEar Violin"),
    MidiInstrumentSpec("flute", 73, "instrument.flute", "ReedEar Flute"),
    MidiInstrumentSpec("ocarina", 79, "instrument.ocarina", "ReedEar Ocarina"),
    MidiInstrumentSpec("accordion", 21, "instrument.accordion", "ReedEar Accordion"),
    MidiInstrumentSpec("acoustic_guitar", 24, "instrument.acoustic_guitar", "ReedEar Guitar"),
    MidiInstrumentSpec("music_box", 10, "instrument.music_box", "ReedEar Music Box"),
)

_INSTRUMENT_BY_ID: dict[str, MidiInstrumentSpec] = {
    spec.instrument_id: spec for spec in MIDI_INSTRUMENTS
}


def get_instrument_spec(instrument_id: str) -> MidiInstrumentSpec:
    """Return MidiInstrumentSpec for instrument_id, falling back to Harmonica (GM 22)."""
    return _INSTRUMENT_BY_ID.get(instrument_id, _INSTRUMENT_BY_ID[DEFAULT_INSTRUMENT_ID])


def instrument_select_options() -> list[tuple[str, str]]:
    """Return (instrument_id, i18n_key) pairs for AppSelect dropdowns."""
    return [(spec.instrument_id, spec.i18n_key) for spec in MIDI_INSTRUMENTS]


def _apply_lowpass(wave: np.ndarray, cutoff_hz: float, sr: int) -> np.ndarray:
    nyq = 0.5 * sr
    norm = min(0.92, max(0.02, cutoff_hz / nyq))
    b, a = butter(2, norm, btype="low")
    return lfilter(b, a, wave).astype(np.float32)


def _adsr_envelope(
    n_samples: int,
    sr: int,
    attack_sec: float,
    release_sec: float,
    decay_tau: float = 0.0,
    sustain_floor: float = 0.0,
) -> np.ndarray:
    t = np.arange(n_samples, dtype=np.float32) / float(sr)
    if decay_tau > 0.0:
        env = sustain_floor + (1.0 - sustain_floor) * np.exp(-t / decay_tau)
    else:
        env = np.ones(n_samples, dtype=np.float32)
    att = min(n_samples // 2, max(1, int(attack_sec * sr)))
    rel = min(n_samples // 2, max(1, int(release_sec * sr)))
    env[:att] *= np.linspace(0.0, 1.0, att, dtype=np.float32)
    env[-rel:] *= np.linspace(1.0, 0.0, rel, dtype=np.float32)
    return env.astype(np.float32)


def _additive_vibrato_wave(
    freq: float,
    t: np.ndarray,
    sr: int,
    harmonics: tuple[float, ...],
    vib_rate: float = 5.3,
    vib_depth: float = 0.0032,
    detune_cents: float = 0.0,
) -> np.ndarray:
    vib = vib_depth * np.clip((t - 0.16) / 0.24, 0.0, 1.0)
    phase = 2.0 * np.pi * freq * (t + (vib / (2.0 * np.pi * vib_rate)) * np.sin(2.0 * np.pi * vib_rate * t))
    nyquist = sr * 0.46
    wave = np.zeros_like(t)
    detune_ratio = 2.0 ** (detune_cents / 1200.0) if abs(detune_cents) > 0.1 else 0.0
    for idx, amp in enumerate(harmonics, start=1):
        if freq * idx < nyquist:
            part = np.sin(phase * idx)
            if detune_ratio > 0.0:
                part = 0.58 * part + 0.42 * np.sin(phase * detune_ratio * idx + 0.4)
            wave += amp * part
    return wave


def _breath_chiff(n_samples: int, sr: int, pitch: int, amount: float, burst_sec: float = 0.028) -> np.ndarray:
    rng = np.random.default_rng(seed=pitch * 97 + n_samples % 251)
    noise = rng.standard_normal(n_samples).astype(np.float32)
    t = np.arange(n_samples, dtype=np.float32) / float(sr)
    burst = np.exp(-t / max(0.008, burst_sec)) * 0.85 + 0.15
    filtered = _apply_lowpass(noise * burst, cutoff_hz=2400.0, sr=sr)
    return filtered * amount


def _render_percussive_string(
    freq: float,
    t: np.ndarray,
    sr: int,
    harmonics: tuple[float, ...],
    base_tau: float,
    inharmonicity: float = 0.00025,
) -> np.ndarray:
    """Render struck/plucked string where upper partials decay faster than fundamental."""
    nyquist = sr * 0.46
    wave = np.zeros_like(t)
    for idx, amp in enumerate(harmonics, start=1):
        f_n = freq * idx * np.sqrt(1.0 + inharmonicity * (idx**2))
        if f_n < nyquist:
            partial_decay = np.exp(-t / max(0.04, base_tau / (1.0 + 0.55 * (idx - 1))))
            wave += amp * np.sin(2.0 * np.pi * f_n * t) * partial_decay
    return wave


def _render_sustained_instrument(
    inst: str,
    midi_pitch: int,
    freq: float,
    t: np.ndarray,
    sr: int,
    harmonica_preset: str,
) -> np.ndarray:
    """Render bowed string, woodwind, accordion, or default free-reed harmonica waveform."""
    n_samples = len(t)
    if inst == "violin":
        harms = (1.0, 0.62, 0.42, 0.28, 0.18, 0.11, 0.06, 0.03)
        raw = _additive_vibrato_wave(freq, t, sr, harms, vib_rate=5.8, vib_depth=0.0045)
        raw = _apply_lowpass(raw, cutoff_hz=min(6200.0, freq * 9.0), sr=sr)
        env = _adsr_envelope(n_samples, sr, attack_sec=0.042, release_sec=0.038)
        return (raw * env * 0.20).astype(np.float32)

    if inst in ("flute", "ocarina"):
        harms = (1.0, 0.22, 0.07, 0.02) if inst == "flute" else (1.0, 0.11, 0.03)
        chiff_amt = 0.014 if inst == "flute" else 0.008
        raw = _additive_vibrato_wave(freq, t, sr, harms, vib_rate=4.9, vib_depth=0.0030)
        raw = raw + _breath_chiff(n_samples, sr, midi_pitch, chiff_amt)
        env = _adsr_envelope(n_samples, sr, attack_sec=0.030, release_sec=0.030)
        return (raw * env * 0.25).astype(np.float32)

    if inst == "accordion":
        harms = (1.0, 0.55, 0.38, 0.20, 0.10, 0.05)
        raw = _additive_vibrato_wave(freq, t, sr, harms, vib_rate=5.0, vib_depth=0.002, detune_cents=10.5)
        raw = _apply_lowpass(raw, cutoff_hz=min(4800.0, freq * 7.5), sr=sr)
        env = _adsr_envelope(n_samples, sr, attack_sec=0.024, release_sec=0.028)
        return (raw * env * 0.21).astype(np.float32)

    detune = 9.0 if harmonica_preset == "tremolo_24" else 0.0
    harms = (1.0, 0.50, 0.34, 0.16, 0.08, 0.04)
    raw = _additive_vibrato_wave(freq, t, sr, harms, vib_rate=5.3, vib_depth=0.0036, detune_cents=detune)
    raw = _apply_lowpass(raw, cutoff_hz=min(4400.0, max(1500.0, freq * 6.5)), sr=sr)
    raw = raw + _breath_chiff(n_samples, sr, midi_pitch, amount=0.010, burst_sec=0.022)
    env = _adsr_envelope(n_samples, sr, attack_sec=0.020, release_sec=0.026)
    return (raw * env * 0.24).astype(np.float32)


def render_instrument_tone(
    midi_pitch: int,
    dur_sec: float,
    sr: int = 44100,
    instrument_id: str = DEFAULT_INSTRUMENT_ID,
    harmonica_preset: str = "chromatic_12",
) -> np.ndarray:
    """Synthesize a mono float32 note waveform tailored to the selected MIDI instrument."""
    n_samples = max(1, int(dur_sec * sr))
    t = np.arange(n_samples, dtype=np.float32) / float(sr)
    freq = 440.0 * (2.0 ** ((midi_pitch - 69) / 12.0))
    inst = get_instrument_spec(instrument_id).instrument_id

    if inst == "piano":
        tau = max(0.28, 1.45 - 0.012 * max(0, midi_pitch - 48))
        raw = _render_percussive_string(freq, t, sr, (1.0, 0.52, 0.26, 0.14, 0.07, 0.03), tau)
        env = _adsr_envelope(n_samples, sr, attack_sec=0.004, release_sec=0.032)
        return (raw * env * 0.25).astype(np.float32)

    if inst == "acoustic_guitar":
        tau = max(0.24, 1.15 - 0.010 * max(0, midi_pitch - 48))
        raw = _render_percussive_string(freq, t, sr, (1.0, 0.68, 0.40, 0.20, 0.09), tau, 0.0001)
        raw = _apply_lowpass(raw, cutoff_hz=min(5200.0, freq * 7.5), sr=sr)
        env = _adsr_envelope(n_samples, sr, attack_sec=0.003, release_sec=0.028)
        return (raw * env * 0.26).astype(np.float32)

    if inst == "music_box":
        tau = max(0.22, 0.85 - 0.006 * max(0, midi_pitch - 60))
        bell = np.sin(2.0 * np.pi * freq * t) * np.exp(-t / tau)
        if freq * 3.0 < sr * 0.45:
            bell += 0.22 * np.sin(2.0 * np.pi * freq * 2.99 * t) * np.exp(-t / (tau * 0.35))
        env = _adsr_envelope(n_samples, sr, attack_sec=0.002, release_sec=0.030)
        return (bell * env * 0.26).astype(np.float32)

    return _render_sustained_instrument(inst, midi_pitch, freq, t, sr, harmonica_preset)

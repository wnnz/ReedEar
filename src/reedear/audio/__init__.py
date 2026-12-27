"""Audio decoding, synthesis, MIDI export, and dual-track playback."""

from reedear.audio.loader import (
    SUPPORTED_AUDIO_EXTS,
    SUPPORTED_MIDI_EXTS,
    compute_waveform_envelope,
    load_audio_file,
    to_mono,
)
from reedear.audio.player import DualTrackPlayer
from reedear.audio.synth import (
    export_score_to_midi,
    synthesize_score_audio,
    synthesize_single_note,
)

__all__ = [
    "SUPPORTED_AUDIO_EXTS",
    "SUPPORTED_MIDI_EXTS",
    "DualTrackPlayer",
    "compute_waveform_envelope",
    "export_score_to_midi",
    "load_audio_file",
    "synthesize_score_audio",
    "synthesize_single_note",
    "to_mono",
]

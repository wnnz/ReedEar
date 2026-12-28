"""Audio decoding, multi-instrument synthesis, MIDI export, and dual-track playback."""

from reedear.audio.instruments import (
    DEFAULT_INSTRUMENT_ID,
    MIDI_INSTRUMENTS,
    MidiInstrumentSpec,
    get_instrument_spec,
    instrument_select_options,
    render_instrument_tone,
)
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
    "DEFAULT_INSTRUMENT_ID",
    "MIDI_INSTRUMENTS",
    "SUPPORTED_AUDIO_EXTS",
    "SUPPORTED_MIDI_EXTS",
    "DualTrackPlayer",
    "MidiInstrumentSpec",
    "compute_waveform_envelope",
    "export_score_to_midi",
    "get_instrument_spec",
    "instrument_select_options",
    "load_audio_file",
    "render_instrument_tone",
    "synthesize_score_audio",
    "synthesize_single_note",
    "to_mono",
]

"""Pure music theory, rhythm quantization, Skyline extraction, and harmonica range tools."""

from reedear.theory.harmonica_range import (
    HARMONICA_SPECS,
    HarmonicaSpec,
    RangeDiagnosis,
    adapt_score_to_harmonica,
    build_demo_score,
    diagnose_and_mark_range,
    get_harmonica_spec,
    transpose_score,
)
from reedear.theory.key_detector import (
    KEY_NAMES,
    detect_global_key,
    detect_section_modulations,
    key_to_pitch_class,
    midi_to_jianpu,
    pitch_class_to_key,
    refresh_score_pitches,
)
from reedear.theory.melody_skyline import (
    cluster_simultaneous_notes,
    extract_skyline_melody,
    merge_lead_and_accompaniment,
)
from reedear.theory.quantizer import clean_raw_notes, quantize_to_score

__all__ = [
    "HARMONICA_SPECS",
    "KEY_NAMES",
    "HarmonicaSpec",
    "RangeDiagnosis",
    "adapt_score_to_harmonica",
    "build_demo_score",
    "clean_raw_notes",
    "cluster_simultaneous_notes",
    "detect_global_key",
    "detect_section_modulations",
    "diagnose_and_mark_range",
    "extract_skyline_melody",
    "get_harmonica_spec",
    "key_to_pitch_class",
    "merge_lead_and_accompaniment",
    "midi_to_jianpu",
    "pitch_class_to_key",
    "quantize_to_score",
    "refresh_score_pitches",
    "transpose_score",
]

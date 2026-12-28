"""Background QThread workers isolating AI inference, downloads, and synthesis from UI."""

from __future__ import annotations

import copy
import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PySide6.QtCore import QThread, Signal

from reedear.audio.instruments import DEFAULT_INSTRUMENT_ID
from reedear.audio.synth import synthesize_score_audio
from reedear.engines.chunking import CancelToken, TranscriptionCancelledError
from reedear.engines.model_manager import ModelManager
from reedear.engines.registry import transcribe_media_file
from reedear.models.raw import RawTranscriptionResult, TranscribeOptions
from reedear.models.score import ScoreDocument
from reedear.theory.harmonica_range import (
    adapt_score_to_harmonica,
    diagnose_and_mark_range,
)
from reedear.theory.quantizer import quantize_to_score

logger = logging.getLogger(__name__)
_ACTIVE_WORKERS: set[QThread] = set()


def wait_all_workers(timeout_ms: int = 5000) -> None:
    """Join all active background QThreads cleanly before shutdown."""
    for worker in list(_ACTIVE_WORKERS):
        if worker.isRunning():
            worker.wait(timeout_ms)
        _ACTIVE_WORKERS.discard(worker)


class _ManagedWorker(QThread):
    """Retains Python reference until QThread finishes to prevent QThread::~QThread abort."""

    def __init__(self) -> None:
        super().__init__()
        self.finished.connect(self._unregister)

    def start(self, priority: QThread.Priority = QThread.Priority.InheritPriority) -> None:
        _ACTIVE_WORKERS.add(self)
        super().start(priority)

    def _unregister(self) -> None:
        _ACTIVE_WORKERS.discard(self)


@dataclass
class TranscriptionJobOutput:
    """Completed payload emitted by TranscribeWorker back to the UI thread."""

    score: ScoreDocument
    raw_result: RawTranscriptionResult
    orig_audio: np.ndarray | None
    synth_audio: np.ndarray
    sr: int


class TranscribeWorker(_ManagedWorker):
    """Runs media decoding, AI engine inference, quantization, and preview synthesis."""

    progress = Signal(int, str)
    finished_ok = Signal(object)
    cancelled = Signal()
    failed = Signal(str)

    def __init__(
        self,
        media_path: str,
        options: TranscribeOptions,
        models_dir: Path,
        notation_mode: str,
        harmonica_preset: str,
        auto_fold: bool,
        soundfont_path: str = "",
        instrument_id: str = DEFAULT_INSTRUMENT_ID,
    ) -> None:
        super().__init__()
        self._path = media_path
        self._options = options
        self._models_dir = models_dir
        self._notation = notation_mode
        self._harmonica = harmonica_preset
        self._auto_fold = auto_fold
        self._sf2 = soundfont_path
        self._instrument = instrument_id
        self.cancel_token = CancelToken()

    def cancel(self) -> None:
        self.cancel_token.cancel()

    def _report(self, frac: float, msg: str) -> None:
        self.progress.emit(int(max(0.0, min(1.0, frac)) * 100), msg)

    def run(self) -> None:
        try:
            res, orig_audio, sr = transcribe_media_file(
                self._path,
                self._options,
                self._models_dir,
                progress_cb=self._report,
                cancel_token=self.cancel_token,
            )
            self.cancel_token.check()
            doc = quantize_to_score(
                res.notes,
                res.beat_grid,
                title=res.detected_title or Path(self._path).stem,
                notation_mode=self._notation,
                harmonica_preset=self._harmonica,
                audio_path=self._path,
            )
            if self._auto_fold:
                adapt_score_to_harmonica(doc, self._harmonica)
            else:
                diagnose_and_mark_range(doc, self._harmonica)

            min_samples = len(orig_audio) if orig_audio is not None else 0
            synth = synthesize_score_audio(
                doc,
                sr=sr,
                soundfont_path=self._sf2,
                min_length_samples=min_samples,
                instrument_id=self._instrument,
            )
            self.finished_ok.emit(
                TranscriptionJobOutput(
                    score=doc,
                    raw_result=res,
                    orig_audio=orig_audio,
                    synth_audio=synth,
                    sr=sr,
                )
            )
        except TranscriptionCancelledError:
            self.cancelled.emit()
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))


class SynthRefreshWorker(_ManagedWorker):
    """Re-renders harmonica preview waveform in background after score edits."""

    finished_ok = Signal(object)

    def __init__(
        self,
        doc: ScoreDocument,
        sr: int = 44100,
        soundfont_path: str = "",
        min_samples: int = 0,
        instrument_id: str = DEFAULT_INSTRUMENT_ID,
    ) -> None:
        super().__init__()
        self._doc = copy.deepcopy(doc)
        self._sr = sr
        self._sf2 = soundfont_path
        self._min_samples = min_samples
        self._instrument = instrument_id

    def run(self) -> None:
        try:
            audio = synthesize_score_audio(
                self._doc,
                sr=self._sr,
                soundfont_path=self._sf2,
                min_length_samples=self._min_samples,
                instrument_id=self._instrument,
            )
            self.finished_ok.emit(audio)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Background synth refresh failed: %s", exc)


class ModelDownloadWorker(_ManagedWorker):
    """Streams model weight file asynchronously with live percentage and cancel support."""

    progress = Signal(int, str)
    finished_ok = Signal(str)
    cancelled = Signal()
    failed = Signal(str)

    def __init__(self, manager: ModelManager, weight_id: str) -> None:
        super().__init__()
        self._manager = manager
        self._weight_id = weight_id
        self.cancel_token = CancelToken()

    def cancel(self) -> None:
        self.cancel_token.cancel()

    def run(self) -> None:
        try:
            self._manager.download_weight(
                self._weight_id,
                progress_cb=lambda f, m: self.progress.emit(int(f * 100), m),
                cancel_token=self.cancel_token,
            )
            self.finished_ok.emit(self._weight_id)
        except TranscriptionCancelledError:
            self.cancelled.emit()
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))

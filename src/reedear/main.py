"""Application entrypoint enforcing clean ROCm GPU env and Windows PyTorch -> PySide6 load order."""

from __future__ import annotations

import os
import sys
import warnings
from pathlib import Path


def _configure_gpu_env() -> None:
    """Configure silent, fast AMD ROCm MIOpen heuristics before importing torch."""
    os.environ.setdefault("MIOPEN_FIND_MODE", "FAST")
    os.environ.setdefault("MIOPEN_LOG_LEVEL", "1")
    os.environ.setdefault("MIOPEN_DEBUG_ENABLE_AI_IMMED_MODE_FALLBACK", "0")
    if "ROCM_SDK_TARGET_FAMILY" not in os.environ:
        for entry in sys.path:
            p = Path(entry)
            if p.is_dir():
                for child in p.glob("_rocm_sdk_libraries_*"):
                    raw = child.name.removeprefix("_rocm_sdk_libraries_")
                    head, sep, tail = raw.rpartition("_")
                    os.environ["ROCM_SDK_TARGET_FAMILY"] = f"{head}-{tail}" if sep else raw
                    return


_configure_gpu_env()
warnings.filterwarnings("ignore", message=".*Efficient attention on Current AMD GPU.*")

# CRITICAL (AGENTS.md Rule 6): Preload torch before PySide6 on Windows to avoid c10.dll clash.
try:
    import torch as _torch_preload
except (ImportError, OSError):
    _torch_preload = None  # type: ignore[assignment]

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from reedear.config import config_store
from reedear.engines.hardware import set_preferred_compute_device
from reedear.i18n import i18n
from reedear.ui.main_window import ReedEarMainWindow
from reedear.ui.theme import theme_manager


def main() -> int:
    """Launch ReedEar (听簧) native Fluent desktop studio."""
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("ReedEar")
    app.setOrganizationName("ReedEar")

    cfg = config_store.config
    set_preferred_compute_device(cfg.compute_device)
    i18n.set_locale(cfg.locale)
    theme_manager.apply_theme(cfg.theme, cfg.accent_hex)

    window = ReedEarMainWindow(config_store)
    window.show()

    if len(sys.argv) > 1:
        window.switchTo(window.studio_page)
        window.studio_page.open_file_path(sys.argv[1])

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

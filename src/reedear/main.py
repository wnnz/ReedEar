"""Application entrypoint enforcing Windows PyTorch -> PySide6 DLL load order."""

from __future__ import annotations

import sys

# CRITICAL (AGENTS.md Rule 6): Preload torch before PySide6 on Windows to avoid c10.dll clash.
try:
    import torch as _torch_preload
except (ImportError, OSError):
    _torch_preload = None  # type: ignore[assignment]

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from reedear.config import config_store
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
    i18n.set_locale(cfg.locale)
    theme_manager.apply_theme(cfg.theme, cfg.accent_hex)

    window = ReedEarMainWindow(config_store)
    window.show()

    if len(sys.argv) > 1:
        window.studio_page.open_file_path(sys.argv[1])

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

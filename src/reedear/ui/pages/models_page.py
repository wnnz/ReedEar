"""AI Model Center page with authentic model names, detailed descriptions, and inline progress."""

from __future__ import annotations

import os
import subprocess
import sys

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import FluentIcon as FIF

from reedear.config import ConfigStore, MirrorChoice
from reedear.engines.hardware import detect_hardware_status
from reedear.engines.model_manager import MODEL_CATALOG, ModelManager, ModelWeightSpec
from reedear.i18n import i18n, tr
from reedear.ui.widgets import (
    AppButton,
    AppCaptionLabel,
    AppCard,
    AppFileDialog,
    AppPrimaryButton,
    AppProgressBar,
    AppScrollArea,
    AppSectionLabel,
    AppSelect,
    AppTitleLabel,
    AppToast,
)
from reedear.ui.workers import ModelDownloadWorker


class _WeightRowWidget(AppCard):
    """Single model checkpoint card showing real name, introduction, status, and inline progress."""

    def __init__(
        self,
        spec: ModelWeightSpec,
        manager: ModelManager,
        on_download: object,
        on_cancel: object,
        on_import: object,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent=parent)
        self.spec = spec
        self._manager = manager
        self._is_downloading = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 14, 18, 14)
        outer.setSpacing(8)

        row = QHBoxLayout()
        row.setSpacing(14)
        left = QVBoxLayout()
        left.setSpacing(4)
        self.lbl_name = AppSectionLabel(raw_text=spec.display_name, parent=self)
        left.addWidget(self.lbl_name)
        if spec.desc_key:
            self.lbl_desc = AppCaptionLabel(text_key=spec.desc_key, parent=self, word_wrap=True)
            left.addWidget(self.lbl_desc)
        self.lbl_status = AppCaptionLabel(parent=self, word_wrap=False)
        left.addWidget(self.lbl_status)
        row.addLayout(left, stretch=1)

        self.btn_dl = AppPrimaryButton("models.btn.download", icon=FIF.DOWNLOAD, parent=self)
        self.btn_cancel = AppButton("models.btn.cancel_dl", icon=FIF.CLOSE, parent=self)
        self.btn_cancel.setVisible(False)
        self.btn_imp = AppButton("models.btn.import_local", icon=FIF.FOLDER, parent=self)
        row.addWidget(self.btn_dl)
        row.addWidget(self.btn_cancel)
        row.addWidget(self.btn_imp)
        outer.addLayout(row)

        self.progress = AppProgressBar(self)
        self.progress.setVisible(False)
        outer.addWidget(self.progress)

        self.btn_dl.clicked.connect(lambda: on_download(spec.weight_id))  # type: ignore[operator]
        self.btn_cancel.clicked.connect(lambda: on_cancel())  # type: ignore[operator]
        self.btn_imp.clicked.connect(lambda: on_import(spec.weight_id))  # type: ignore[operator]
        self._unsub = i18n.subscribe(lambda _: self.refresh_status())
        self.refresh_status()

    def set_downloading_state(
        self, active: bool, busy_elsewhere: bool = False, pct: int = 0, detail: str = ""
    ) -> None:
        """Show inline progress bar and cancel button inside THIS card when downloading."""
        self._is_downloading = active
        self.progress.setVisible(active)
        self.btn_cancel.setVisible(active)
        self.btn_dl.setVisible(not active)
        self.btn_dl.setEnabled(not busy_elsewhere)
        self.btn_imp.setEnabled(not active and not busy_elsewhere)
        if active:
            self.progress.setValue(max(1, min(100, pct)))
            self.lbl_status.set_text_key("models.status.downloading", pct=pct, detail=detail)
        else:
            self.refresh_status()

    def refresh_status(self) -> None:
        if self._is_downloading:
            return
        if self._manager.is_ready(self.spec.weight_id):
            sz = self._manager.formatted_local_size(self.spec.weight_id)
            self.lbl_status.set_text_key("models.status.ready", size=sz)
        else:
            self.lbl_status.set_text_key("models.status.missing", size=self.spec.approx_size_label)


class ModelsPage(AppScrollArea):
    """Displays built-in and downloadable models with authentic names, descriptions, and downloaders."""

    models_changed = Signal()

    def __init__(self, store: ConfigStore, parent: QWidget | None = None) -> None:
        super().__init__(parent=parent)
        self.setObjectName("models_page")
        self._store = store
        self._hw = detect_hardware_status()
        self._manager = ModelManager(
            models_dir=store.config.resolved_models_dir(),
            mirror=store.config.mirror,
        )
        self._dl_worker: ModelDownloadWorker | None = None
        self._active_weight_id: str = ""
        self._weight_rows: dict[str, _WeightRowWidget] = {}

        container = QWidget(self)
        self.setWidget(container)
        root = QVBoxLayout(container)
        root.setContentsMargins(28, 22, 28, 28)
        root.setSpacing(12)

        hdr = QHBoxLayout()
        hdr.addWidget(AppTitleLabel("models.title", parent=container))
        hdr.addStretch(1)
        self.lbl_hw = AppSectionLabel(raw_text=self._hw.badge_text(i18n.locale), parent=container)
        hdr.addWidget(self.lbl_hw)
        root.addLayout(hdr)
        self._unsub_hw = i18n.subscribe(
            lambda loc: self.lbl_hw.set_raw_text(self._hw.badge_text(loc))
        )

        root.addWidget(AppCaptionLabel("models.subtitle", parent=container))
        root.addLayout(self._build_top_controls(container))
        self._populate_cards(root, container)
        root.addStretch(1)

    def _populate_cards(self, root: QVBoxLayout, container: QWidget) -> None:
        root.addWidget(self._build_builtin_card(container))
        for spec in MODEL_CATALOG:
            w_row = _WeightRowWidget(
                spec,
                self._manager,
                on_download=self._start_download,
                on_cancel=self._cancel_download,
                on_import=self._import_local,
                parent=container,
            )
            self._weight_rows[spec.weight_id] = w_row
            root.addWidget(w_row)

    def _build_builtin_card(self, parent: QWidget) -> AppCard:
        card = AppCard(parent=parent)
        box = QVBoxLayout(card)
        box.setContentsMargins(18, 14, 18, 14)
        box.setSpacing(4)
        box.addWidget(AppSectionLabel("models.builtin.title", parent=card))
        box.addWidget(AppCaptionLabel("models.builtin.desc", parent=card, word_wrap=True))
        box.addWidget(AppCaptionLabel("models.status.builtin", parent=card, word_wrap=False))
        return card

    def _build_top_controls(self, parent: QWidget) -> QHBoxLayout:
        bar = QHBoxLayout()
        bar.setSpacing(10)
        bar.addWidget(AppSectionLabel("models.mirror_label", parent=parent))

        self.sel_mirror = AppSelect(
            [
                ("hf_mirror", "models.mirror.hf_mirror"),
                ("huggingface", "models.mirror.huggingface"),
            ],
            parent=parent,
        )
        self.sel_mirror.set_value(self._store.config.mirror)
        self.sel_mirror.value_changed.connect(self._on_mirror_changed)
        bar.addWidget(self.sel_mirror)

        btn_refresh = AppButton("models.btn.refresh", icon=FIF.SYNC, parent=parent)
        btn_open = AppButton("models.btn.open_dir", icon=FIF.FOLDER, parent=parent)
        btn_refresh.clicked.connect(self._on_manual_refresh)
        btn_open.clicked.connect(self._open_models_dir)
        bar.addStretch(1)
        bar.addWidget(btn_refresh)
        bar.addWidget(btn_open)
        return bar

    def _on_mirror_changed(self, val: str) -> None:
        choice: MirrorChoice = "huggingface" if val == "huggingface" else "hf_mirror"
        self._manager.mirror = choice
        self._store.config.mirror = choice
        self._store.save()

    def _on_manual_refresh(self) -> None:
        self.refresh_all()
        self.models_changed.emit()

    def refresh_all(self) -> None:
        self._manager.models_dir = self._store.config.resolved_models_dir()
        for row in self._weight_rows.values():
            row.refresh_status()

    def _sync_download_ui(self, active_wid: str, pct: int = 0, detail: str = "") -> None:
        for wid, row in self._weight_rows.items():
            is_target = bool(active_wid and wid == active_wid)
            busy_other = bool(active_wid and wid != active_wid)
            row.set_downloading_state(is_target, busy_other, pct=pct, detail=detail)

    def _start_download(self, weight_id: str) -> None:
        if self._dl_worker is not None and self._dl_worker.isRunning():
            return
        self._active_weight_id = weight_id
        spec = self._manager.get_spec(weight_id)
        self._sync_download_ui(weight_id, pct=1, detail=spec.display_name)

        self._dl_worker = ModelDownloadWorker(self._manager, weight_id)
        self._dl_worker.progress.connect(
            lambda p, msg: self._sync_download_ui(self._active_weight_id, pct=p, detail=msg)
        )
        self._dl_worker.finished_ok.connect(self._on_dl_done)
        self._dl_worker.cancelled.connect(self._on_dl_cancelled)
        self._dl_worker.failed.connect(self._on_dl_failed)
        self._dl_worker.start()

    def _cancel_download(self) -> None:
        if self._dl_worker is not None and self._dl_worker.isRunning():
            self._dl_worker.cancel()

    def _on_dl_done(self, weight_id: str) -> None:
        self._active_weight_id = ""
        self._sync_download_ui("")
        self.refresh_all()
        self.models_changed.emit()
        spec = self._manager.get_spec(weight_id)
        AppToast.success(self, tr("toast.model_downloaded", name=spec.display_name))

    def _on_dl_cancelled(self) -> None:
        self._active_weight_id = ""
        self._sync_download_ui("")
        AppToast.info(self, tr("toast.transcribe_cancelled"))

    def _on_dl_failed(self, err: str) -> None:
        self._active_weight_id = ""
        self._sync_download_ui("")
        AppToast.error(self, tr("toast.model_error", err=err))

    def _import_local(self, weight_id: str) -> None:
        spec = self._manager.get_spec(weight_id)
        src = AppFileDialog.open_file(
            self, "models.btn.import_local", f"Model ({spec.filename} *.*)"
        )
        if src:
            try:
                self._manager.import_local_file(weight_id, src)
                self.refresh_all()
                self.models_changed.emit()
                AppToast.success(self, tr("toast.model_downloaded", name=spec.display_name))
            except (OSError, ValueError) as exc:
                AppToast.error(self, tr("toast.model_error", err=str(exc)))

    def _open_models_dir(self) -> None:
        folder = str(self._store.config.resolved_models_dir())
        try:
            if sys.platform.startswith("win"):
                os.startfile(folder)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", folder])
            else:
                subprocess.Popen(["xdg-open", folder])
        except OSError:
            AppToast.info(self, folder)

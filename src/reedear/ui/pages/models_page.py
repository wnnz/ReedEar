"""AI Model Center page managing the 3 transcription engines, hardware badge, and downloads."""

from __future__ import annotations

import os
import subprocess
import sys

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
    """Single downloadable/importable model checkpoint row."""

    def __init__(
        self,
        spec: ModelWeightSpec,
        manager: ModelManager,
        on_download: object,
        on_import: object,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent=parent)
        self.spec = spec
        self._manager = manager

        row = QHBoxLayout(self)
        row.setContentsMargins(16, 12, 16, 12)
        row.setSpacing(12)

        left = QVBoxLayout()
        left.setSpacing(2)
        self.lbl_name = AppSectionLabel(raw_text=spec.display_name, parent=self)
        self.lbl_status = AppCaptionLabel(parent=self)
        left.addWidget(self.lbl_name)
        left.addWidget(self.lbl_status)
        row.addLayout(left, stretch=1)

        self.btn_dl = AppPrimaryButton("models.btn.download", icon=FIF.DOWNLOAD, parent=self)
        self.btn_imp = AppButton("models.btn.import_local", icon=FIF.FOLDER, parent=self)
        row.addWidget(self.btn_dl)
        row.addWidget(self.btn_imp)

        self.btn_dl.clicked.connect(lambda: on_download(spec.weight_id))  # type: ignore[operator]
        self.btn_imp.clicked.connect(lambda: on_import(spec.weight_id))  # type: ignore[operator]
        self._unsub = i18n.subscribe(lambda _: self.refresh_status())
        self.refresh_status()

    def refresh_status(self) -> None:
        if self._manager.is_ready(self.spec.weight_id):
            sz = self._manager.formatted_local_size(self.spec.weight_id)
            self.lbl_status.set_text_key("models.status.ready", size=sz)
        else:
            self.lbl_status.set_text_key("models.status.missing", size=self.spec.approx_size_label)


class ModelsPage(AppScrollArea):
    """Displays hardware acceleration badge, 3 engine descriptions, mirror toggle, and downloaders."""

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
        self._weight_rows: list[_WeightRowWidget] = []

        container = QWidget(self)
        self.setWidget(container)
        root = QVBoxLayout(container)
        root.setContentsMargins(28, 22, 28, 28)
        root.setSpacing(14)

        hdr = QHBoxLayout()
        hdr.addWidget(AppTitleLabel("models.title", parent=container))
        hdr.addStretch(1)
        self.lbl_hw = AppSectionLabel(
            raw_text=self._hw.badge_text(i18n.locale), parent=container
        )
        hdr.addWidget(self.lbl_hw)
        root.addLayout(hdr)
        self._unsub_hw = i18n.subscribe(
            lambda loc: self.lbl_hw.set_raw_text(self._hw.badge_text(loc))
        )

        root.addWidget(AppCaptionLabel("models.subtitle", parent=container))
        root.addLayout(self._build_top_controls(container))

        dl_bar = QHBoxLayout()
        self.progress = AppProgressBar(container)
        self.progress.setVisible(False)
        self.btn_cancel = AppButton("models.btn.cancel_dl", icon=FIF.CLOSE, parent=container)
        self.btn_cancel.setVisible(False)
        self.btn_cancel.clicked.connect(self._cancel_download)
        dl_bar.addWidget(self.progress, stretch=1)
        dl_bar.addWidget(self.btn_cancel)
        root.addLayout(dl_bar)
        self._populate_cards(root, container)
        root.addStretch(1)

    def _populate_cards(self, root: QVBoxLayout, container: QWidget) -> None:
        for title_k, desc_k in (
            ("models.card.lite.title", "models.card.lite.desc"),
            ("models.card.vocal.title", "models.card.vocal.desc"),
            ("models.card.anime.title", "models.card.anime.desc"),
        ):
            root.addWidget(self._build_engine_info_card(title_k, desc_k, container))

        for spec in MODEL_CATALOG:
            w_row = _WeightRowWidget(
                spec,
                self._manager,
                on_download=self._start_download,
                on_import=self._import_local,
                parent=container,
            )
            self._weight_rows.append(w_row)
            root.addWidget(w_row)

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
        btn_refresh.clicked.connect(self.refresh_all)
        btn_open.clicked.connect(self._open_models_dir)
        bar.addStretch(1)
        bar.addWidget(btn_refresh)
        bar.addWidget(btn_open)
        return bar

    def _build_engine_info_card(self, title_key: str, desc_key: str, parent: QWidget) -> AppCard:
        card = AppCard(parent=parent)
        box = QVBoxLayout(card)
        box.setContentsMargins(16, 12, 16, 12)
        box.setSpacing(4)
        box.addWidget(AppSectionLabel(title_key, parent=card))
        box.addWidget(AppCaptionLabel(desc_key, parent=card))
        return card

    def _on_mirror_changed(self, val: str) -> None:
        choice: MirrorChoice = "huggingface" if val == "huggingface" else "hf_mirror"
        self._manager.mirror = choice
        self._store.config.mirror = choice
        self._store.save()

    def refresh_all(self) -> None:
        self._manager.models_dir = self._store.config.resolved_models_dir()
        for row in self._weight_rows:
            row.refresh_status()

    def _start_download(self, weight_id: str) -> None:
        if self._dl_worker is not None and self._dl_worker.isRunning():
            return
        self.progress.setValue(1)
        self.progress.setVisible(True)
        self.btn_cancel.setVisible(True)
        self._dl_worker = ModelDownloadWorker(self._manager, weight_id)
        self._dl_worker.progress.connect(lambda p, _: self.progress.setValue(p))
        self._dl_worker.finished_ok.connect(self._on_dl_done)
        self._dl_worker.cancelled.connect(self._on_dl_cancelled)
        self._dl_worker.failed.connect(self._on_dl_failed)
        self._dl_worker.start()

    def _cancel_download(self) -> None:
        if self._dl_worker is not None and self._dl_worker.isRunning():
            self._dl_worker.cancel()

    def _on_dl_done(self, weight_id: str) -> None:
        self.progress.setVisible(False)
        self.btn_cancel.setVisible(False)
        self.refresh_all()
        spec = self._manager.get_spec(weight_id)
        AppToast.success(self, tr("toast.model_downloaded", name=spec.display_name))

    def _on_dl_cancelled(self) -> None:
        self.progress.setVisible(False)
        self.btn_cancel.setVisible(False)
        AppToast.info(self, tr("toast.transcribe_cancelled"))

    def _on_dl_failed(self, err: str) -> None:
        self.progress.setVisible(False)
        self.btn_cancel.setVisible(False)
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

"""Local Score Library & Song Project Hub page (default startup view)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import FluentIcon as FIF

from reedear.config import ConfigStore
from reedear.i18n import i18n, tr
from reedear.models.workspace import (
    ProjectSummary,
    delete_song_project,
    discover_projects,
)
from reedear.ui.pages.library_helpers import (
    open_folder_in_shell,
    prompt_change_and_migrate_library_dir,
    prompt_new_song_project,
)
from reedear.ui.widgets import (
    AppButton,
    AppCaptionLabel,
    AppCard,
    AppConfirmDialog,
    AppFileDialog,
    AppLineEdit,
    AppPrimaryButton,
    AppScrollArea,
    AppSectionLabel,
    AppTitleLabel,
    AppToolButton,
)


class LibraryPage(AppScrollArea):
    """Project-based Score Library: create one project per song, resume, search, and migrate."""

    open_project_requested = Signal(str)
    new_project_created = Signal(str, str, str)
    storage_dir_changed = Signal(str)

    def __init__(self, store: ConfigStore, parent: QWidget | None = None) -> None:
        super().__init__(parent=parent)
        self.setObjectName("library_page")
        self._store = store

        self._container = QWidget(self)
        self.setWidget(self._container)
        self._root = QVBoxLayout(self._container)
        self._root.setContentsMargins(28, 20, 28, 28)
        self._root.setSpacing(12)

        self._root.addLayout(self._build_header_row())
        self._root.addWidget(AppCaptionLabel("library.subtitle", parent=self._container))

        self.lbl_storage = AppCaptionLabel(parent=self._container, word_wrap=False)
        self._root.addWidget(self.lbl_storage)
        self._root.addLayout(self._build_search_row())

        self._list_box = QVBoxLayout()
        self._list_box.setSpacing(10)
        self._root.addLayout(self._list_box)
        self._root.addStretch(1)

        self._unsub_i18n = i18n.subscribe(lambda _: self.refresh_projects())
        self.refresh_projects()

    def _build_header_row(self) -> QHBoxLayout:
        hdr = QHBoxLayout()
        hdr.setSpacing(8)
        hdr.addWidget(AppTitleLabel("library.title", parent=self._container))
        hdr.addStretch(1)

        self.btn_new = AppPrimaryButton("library.btn.new_project", icon=FIF.ADD, parent=self._container)
        self.btn_import_ext = AppButton("library.btn.open_external", icon=FIF.FOLDER, parent=self._container)
        self.btn_change_dir = AppButton("library.btn.change_dir", icon=FIF.SETTING, parent=self._container)
        self.btn_open_dir = AppToolButton(FIF.FOLDER_ADD, "library.btn.open_dir", parent=self._container)

        self.btn_new.clicked.connect(self._on_create_project)
        self.btn_import_ext.clicked.connect(self._on_open_external)
        self.btn_change_dir.clicked.connect(self._on_change_storage_dir)
        self.btn_open_dir.clicked.connect(
            lambda: open_folder_in_shell(self._store.config.resolved_projects_dir(), self)
        )
        for w in (self.btn_new, self.btn_import_ext, self.btn_change_dir, self.btn_open_dir):
            hdr.addWidget(w)
        return hdr

    def _build_search_row(self) -> QHBoxLayout:
        search_row = QHBoxLayout()
        search_row.setSpacing(8)
        self.edit_search = AppLineEdit("library.search_placeholder", parent=self._container)
        self.edit_search.textChanged.connect(lambda _: self.refresh_projects())
        btn_refresh = AppToolButton(FIF.SYNC, "models.btn.refresh", parent=self._container)
        btn_refresh.clicked.connect(self.refresh_projects)
        search_row.addWidget(self.edit_search, stretch=1)
        search_row.addWidget(btn_refresh)
        return search_row

    def refresh_projects(self) -> None:
        proj_dir = self._store.config.resolved_projects_dir()
        self.lbl_storage.set_text_key("library.storage_current", path=str(proj_dir))

        while self._list_box.count() > 0:
            item = self._list_box.takeAt(0)
            if (w := item.widget()) is not None:
                w.deleteLater()

        query = self.edit_search.text().strip().lower()
        projects = discover_projects(proj_dir, self._store.config.recent_projects)
        filtered = [
            p
            for p in projects
            if not query or query in p.title.lower() or query in str(p.project_dir).lower()
        ]
        if not filtered:
            self._list_box.addWidget(self._build_empty_card())
            return

        for summary in filtered:
            self._list_box.addWidget(self._build_project_card(summary))

    def _build_empty_card(self) -> AppCard:
        card = AppCard(parent=self._container)
        box = QVBoxLayout(card)
        box.setContentsMargins(20, 20, 20, 20)
        box.setSpacing(10)
        box.addWidget(AppCaptionLabel("library.empty", parent=card))
        btn = AppPrimaryButton("library.btn.new_project", icon=FIF.ADD, parent=card)
        btn.clicked.connect(self._on_create_project)
        box.addWidget(btn)
        return card

    def _build_project_card(self, summary: ProjectSummary) -> AppCard:
        card = AppCard(parent=self._container)
        row = QHBoxLayout(card)
        row.setContentsMargins(16, 12, 16, 12)
        row.setSpacing(10)

        info = QVBoxLayout()
        info.setSpacing(3)
        info.addWidget(AppSectionLabel(raw_text=summary.title, parent=card))
        harm_label = tr(f"studio.harmonica.{summary.harmonica_preset}")
        meta_txt = tr(
            "library.card.meta",
            key=summary.key_signature,
            meter=summary.time_signature,
            bpm=round(summary.bpm),
            measures=summary.measure_count,
            harmonica=harm_label,
            updated=summary.updated_at,
        )
        info.addWidget(AppCaptionLabel(raw_text=meta_txt, parent=card, word_wrap=False))
        info.addWidget(
            AppCaptionLabel(raw_text=str(summary.project_dir), parent=card, word_wrap=False)
        )
        row.addLayout(info, stretch=1)

        file_str = str(summary.project_file)
        btn_open = AppPrimaryButton("library.btn.open", icon=FIF.CARE_RIGHT_SOLID, parent=card)
        btn_dir = AppToolButton(FIF.FOLDER, "library.btn.reveal_folder", parent=card)
        btn_del = AppToolButton(FIF.DELETE, "library.btn.delete_file", parent=card)
        btn_open.clicked.connect(lambda: self.open_project_requested.emit(file_str))
        btn_dir.clicked.connect(lambda: open_folder_in_shell(summary.project_dir, self))
        btn_del.clicked.connect(lambda: self._confirm_delete(summary))
        for b in (btn_open, btn_dir, btn_del):
            row.addWidget(b)
        return card

    def _on_create_project(self) -> None:
        created = prompt_new_song_project(self, self._store)
        if created is not None:
            proj_file, managed_media, engine_id = created
            self.refresh_projects()
            self.new_project_created.emit(proj_file, managed_media, engine_id)

    def _on_open_external(self) -> None:
        path = AppFileDialog.open_file(
            self,
            "library.btn.open_external",
            "ReedEar Project (*.reedear.json *.json)",
            str(self._store.config.resolved_projects_dir()),
        )
        if path and Path(path).exists():
            self._store.config.add_recent_project(path)
            self._store.save()
            self.refresh_projects()
            self.open_project_requested.emit(path)

    def _on_change_storage_dir(self) -> None:
        new_dir = prompt_change_and_migrate_library_dir(self, self._store)
        if new_dir is not None:
            self.refresh_projects()
            self.storage_dir_changed.emit(str(new_dir))

    def _confirm_delete(self, summary: ProjectSummary) -> None:
        dlg = AppConfirmDialog(
            title_text=tr("library.delete.confirm_title"),
            body_text=tr("library.delete.confirm_body", title=summary.title),
            confirm_text=tr("library.btn.delete_file"),
            parent=self.window(),
        )
        if not dlg.exec():
            return
        file_str = str(summary.project_file)
        self._store.config.recent_projects = [
            x for x in self._store.config.recent_projects if Path(x).resolve() != summary.project_file
        ]
        if self._store.config.last_project_path == file_str:
            self._store.config.last_project_path = ""
        self._store.save()
        delete_song_project(summary.project_file, self._store.config.resolved_projects_dir())
        self.refresh_projects()

"""Local Score Library page listing recent & auto-drafted .reedear.json score projects."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import FluentIcon as FIF

from reedear.config import ConfigStore
from reedear.ui.widgets import (
    AppButton,
    AppCaptionLabel,
    AppCard,
    AppLineEdit,
    AppPrimaryButton,
    AppScrollArea,
    AppSectionLabel,
    AppTitleLabel,
    AppToolButton,
)


class LibraryPage(AppScrollArea):
    """Displays saved local .reedear.json projects with live search and management."""

    open_project_requested = Signal(str)

    def __init__(self, store: ConfigStore, parent: QWidget | None = None) -> None:
        super().__init__(parent=parent)
        self.setObjectName("library_page")
        self._store = store

        self._container = QWidget(self)
        self.setWidget(self._container)
        self._root = QVBoxLayout(self._container)
        self._root.setContentsMargins(28, 22, 28, 28)
        self._root.setSpacing(12)

        self._root.addWidget(AppTitleLabel("library.title", parent=self._container))
        self._root.addWidget(AppCaptionLabel("library.subtitle", parent=self._container))

        search_row = QHBoxLayout()
        self.edit_search = AppLineEdit("library.search_placeholder", parent=self._container)
        self.edit_search.textChanged.connect(lambda _: self.refresh_projects())
        btn_refresh = AppToolButton(FIF.SYNC, "models.btn.refresh", parent=self._container)
        btn_refresh.clicked.connect(self.refresh_projects)
        search_row.addWidget(self.edit_search, stretch=1)
        search_row.addWidget(btn_refresh)
        self._root.addLayout(search_row)

        self._list_box = QVBoxLayout()
        self._list_box.setSpacing(10)
        self._root.addLayout(self._list_box)
        self._root.addStretch(1)

        self.refresh_projects()

    def refresh_projects(self) -> None:
        while self._list_box.count() > 0:
            item = self._list_box.takeAt(0)
            if (w := item.widget()) is not None:
                w.deleteLater()

        query = self.edit_search.text().strip().lower()
        seen: list[str] = []
        for p_str in self._store.config.recent_projects:
            if Path(p_str).exists() and p_str not in seen:
                seen.append(p_str)
        for fp in sorted(
            self._store.config.resolved_projects_dir().glob("*.reedear.json"),
            key=lambda f: f.stat().st_mtime,
            reverse=True,
        ):
            resolved = str(fp.resolve())
            if resolved not in seen:
                seen.append(resolved)

        filtered = [p for p in seen if not query or query in p.lower()]
        if not filtered:
            self._list_box.addWidget(AppCaptionLabel("library.empty", parent=self._container))
            return

        for p_str in filtered:
            self._list_box.addWidget(self._build_project_card(p_str))

    def _build_project_card(self, file_path: str) -> AppCard:
        p = Path(file_path)
        card = AppCard(parent=self._container)
        row = QHBoxLayout(card)
        row.setContentsMargins(16, 12, 16, 12)
        row.setSpacing(10)

        info = QVBoxLayout()
        info.setSpacing(2)
        clean_name = p.name.replace(".reedear.json", "")
        info.addWidget(AppSectionLabel(raw_text=clean_name, parent=card))
        info.addWidget(AppCaptionLabel(raw_text=str(p), parent=card, word_wrap=False))
        row.addLayout(info, stretch=1)

        btn_open = AppPrimaryButton("library.btn.open", icon=FIF.FOLDER, parent=card)
        btn_rem = AppButton("library.btn.remove", parent=card)
        btn_del = AppToolButton(FIF.DELETE, "library.btn.delete_file", parent=card)
        btn_open.clicked.connect(lambda: self.open_project_requested.emit(file_path))
        btn_rem.clicked.connect(lambda: self._remove_entry(file_path, delete_disk=False))
        btn_del.clicked.connect(lambda: self._remove_entry(file_path, delete_disk=True))
        for b in (btn_open, btn_rem, btn_del):
            row.addWidget(b)
        return card

    def _remove_entry(self, file_path: str, delete_disk: bool = False) -> None:
        self._store.config.recent_projects = [
            x for x in self._store.config.recent_projects if x != file_path
        ]
        self._store.save()
        if delete_disk:
            Path(file_path).unlink(missing_ok=True)
        self.refresh_projects()

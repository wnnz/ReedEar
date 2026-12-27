"""Local Score Library page listing recent .reedear.json score projects."""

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
    AppPrimaryButton,
    AppScrollArea,
    AppSectionLabel,
    AppTitleLabel,
)


class LibraryPage(AppScrollArea):
    """Displays saved local .reedear.json projects for 1-click reopening."""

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

        self._list_box = QVBoxLayout()
        self._list_box.setSpacing(10)
        self._root.addLayout(self._list_box)
        self._root.addStretch(1)

        self.refresh_projects()

    def refresh_projects(self) -> None:
        while self._list_box.count() > 0:
            item = self._list_box.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        # Merge recent_projects with any .reedear.json files in ~/.reedear/projects
        seen: list[str] = []
        for p_str in self._store.config.recent_projects:
            if Path(p_str).exists() and p_str not in seen:
                seen.append(p_str)
        for fp in sorted(self._store.config.resolved_projects_dir().glob("*.reedear.json")):
            resolved = str(fp.resolve())
            if resolved not in seen:
                seen.append(resolved)

        if not seen:
            self._list_box.addWidget(AppCaptionLabel("library.empty", parent=self._container))
            return

        for p_str in seen:
            self._list_box.addWidget(self._build_project_card(p_str))

    def _build_project_card(self, file_path: str) -> AppCard:
        p = Path(file_path)
        card = AppCard(parent=self._container)
        row = QHBoxLayout(card)
        row.setContentsMargins(16, 12, 16, 12)
        row.setSpacing(12)

        info = QVBoxLayout()
        info.setSpacing(2)
        clean_name = p.name.replace(".reedear.json", "")
        info.addWidget(AppSectionLabel(raw_text=clean_name, parent=card))
        info.addWidget(AppCaptionLabel(raw_text=str(p), parent=card))
        row.addLayout(info, stretch=1)

        btn_open = AppPrimaryButton("library.btn.open", icon=FIF.FOLDER, parent=card)
        btn_rem = AppButton("library.btn.remove", icon=FIF.DELETE, parent=card)
        btn_open.clicked.connect(lambda: self.open_project_requested.emit(file_path))
        btn_rem.clicked.connect(lambda: self._remove_entry(file_path))
        row.addWidget(btn_open)
        row.addWidget(btn_rem)
        return card

    def _remove_entry(self, file_path: str) -> None:
        self._store.config.recent_projects = [
            x for x in self._store.config.recent_projects if x != file_path
        ]
        self._store.save()
        self.refresh_projects()

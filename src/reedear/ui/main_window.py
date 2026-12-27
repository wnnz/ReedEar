"""Main FluentWindow desktop shell for ReedEar (听簧)."""

from __future__ import annotations

from PySide6.QtGui import QCloseEvent
from qfluentwidgets import FluentIcon as FIF
from qfluentwidgets import FluentWindow, NavigationItemPosition

from reedear.config import ConfigStore, config_store
from reedear.i18n import i18n, tr
from reedear.ui.pages import LibraryPage, ModelsPage, SettingsPage, StudioPage
from reedear.ui.workers import wait_all_workers


class ReedEarMainWindow(FluentWindow):
    """Zero-WebView Win11 Fluent desktop window hosting Studio, Models, Library & Settings."""

    def __init__(self, store: ConfigStore | None = None) -> None:
        super().__init__()
        self._store = store or config_store
        self.resize(1340, 880)
        self.setMinimumSize(1024, 680)

        self.studio_page = StudioPage(self._store, self)
        self.models_page = ModelsPage(self._store, self)
        self.library_page = LibraryPage(self._store, self)
        self.settings_page = SettingsPage(self._store, self)

        self._nav_items: list[tuple[object, str]] = []
        self._setup_navigation()
        self._connect_cross_page_signals()

        self._unsub_i18n = i18n.subscribe(self._refresh_window_texts)
        self._refresh_window_texts(i18n.locale)

    def _setup_navigation(self) -> None:
        n1 = self.addSubInterface(self.studio_page, FIF.MUSIC, tr("nav.studio"))
        n2 = self.addSubInterface(self.models_page, FIF.ROBOT, tr("nav.models"))
        n3 = self.addSubInterface(self.library_page, FIF.BOOK_SHELF, tr("nav.library"))
        n4 = self.addSubInterface(
            self.settings_page,
            FIF.SETTING,
            tr("nav.settings"),
            NavigationItemPosition.BOTTOM,
        )
        self._nav_items = [
            (n1, "nav.studio"),
            (n2, "nav.models"),
            (n3, "nav.library"),
            (n4, "nav.settings"),
        ]

    def _connect_cross_page_signals(self) -> None:
        self.studio_page.project_saved.connect(self.library_page.refresh_projects)
        self.library_page.open_project_requested.connect(self._open_from_library)

    def _open_from_library(self, project_path: str) -> None:
        self.switchTo(self.studio_page)
        self.studio_page.open_file_path(project_path)

    def _refresh_window_texts(self, _locale: str) -> None:
        self.setWindowTitle(f"{tr('app.name')} — {tr('app.subtitle')}")
        for nav_widget, text_key in self._nav_items:
            if hasattr(nav_widget, "setText"):
                nav_widget.setText(tr(text_key))  # type: ignore[attr-defined]

    def closeEvent(self, event: QCloseEvent) -> None:
        self.studio_page._timer.stop()
        self.studio_page.player.close()
        wait_all_workers(3000)
        super().closeEvent(event)

"""Main FluentWindow desktop shell for ReedEar (听簧) with DPI-aware border resizing."""

from __future__ import annotations

import ctypes
import sys
from ctypes.wintypes import MSG

from PySide6.QtCore import QByteArray
from PySide6.QtGui import QCloseEvent
from qfluentwidgets import FluentIcon as FIF
from qfluentwidgets import FluentWindow, NavigationItemPosition

from reedear.config import ConfigStore, config_store
from reedear.i18n import i18n, tr
from reedear.ui.pages import LibraryPage, ModelsPage, SettingsPage, StudioPage
from reedear.ui.workers import wait_all_workers


def _win32_hit_test_resize_border(window: FluentWindow, message_addr: int) -> int | None:
    """Return Win32 HT* border resize code when cursor is within DPI-scaled window frame."""
    import win32api
    import win32con
    import win32gui

    msg = MSG.from_address(message_addr)
    if not msg.hWnd or msg.message != win32con.WM_NCHITTEST:
        return None
    wh = window.windowHandle()
    if wh is None or int(msg.hWnd) != int(wh.winId()):
        return None
    if not getattr(window, "_isResizeEnabled", True) or window.isMaximized() or window.isFullScreen():
        return None

    lparam = int(msg.lParam)
    sx = ctypes.c_short(lparam & 0xFFFF).value
    sy = ctypes.c_short((lparam >> 16) & 0xFFFF).value
    if sx == 0 and sy == 0:
        sx, sy = win32api.GetCursorPos()

    x_pos, y_pos = win32gui.ScreenToClient(msg.hWnd, (sx, sy))
    left, top, right, bottom = win32gui.GetClientRect(msg.hWnd)
    w, h = right - left, bottom - top
    bw = max(7, round(8 * window.devicePixelRatioF()))

    lx, rx = x_pos < bw, x_pos > w - bw
    ty, by = y_pos < bw, y_pos > h - bw
    # Preserve top-right caption buttons (min/max/close & Win11 Snap Layouts) except outer corner
    if ty and not rx and (w - 140) <= x_pos <= (w - bw) and y_pos >= 3:
        return None
    if lx and ty:
        return int(win32con.HTTOPLEFT)
    if rx and ty:
        return int(win32con.HTTOPRIGHT)
    if lx and by:
        return int(win32con.HTBOTTOMLEFT)
    if rx and by:
        return int(win32con.HTBOTTOMRIGHT)
    if ty:
        return int(win32con.HTTOP)
    if by:
        return int(win32con.HTBOTTOM)
    if lx:
        return int(win32con.HTLEFT)
    if rx:
        return int(win32con.HTRIGHT)
    return None


class ReedEarMainWindow(FluentWindow):
    """Zero-WebView Win11 Fluent desktop window opening into Score Library by default."""

    BORDER_WIDTH = 8

    def __init__(self, store: ConfigStore | None = None) -> None:
        super().__init__()
        self._store = store or config_store
        self.resize(1340, 860)
        self.setMinimumSize(940, 640)

        self.navigationInterface.setExpandWidth(180)
        self.navigationInterface.setMinimumExpandWidth(1200)

        self.library_page = LibraryPage(self._store, self)
        self.studio_page = StudioPage(self._store, self)
        self.models_page = ModelsPage(self._store, self)
        self.settings_page = SettingsPage(self._store, self)

        self._nav_items: list[tuple[object, str]] = []
        self._setup_navigation()
        self._connect_cross_page_signals()

        self._unsub_i18n = i18n.subscribe(self._refresh_window_texts)
        self._refresh_window_texts(i18n.locale)

    def _setup_navigation(self) -> None:
        # Default startup page is the Score Library (Project Hub)
        n_lib = self.addSubInterface(self.library_page, FIF.BOOK_SHELF, tr("nav.library"))
        n_stu = self.addSubInterface(self.studio_page, FIF.MUSIC, tr("nav.studio"))
        n_mod = self.addSubInterface(self.models_page, FIF.ROBOT, tr("nav.models"))
        n_set = self.addSubInterface(
            self.settings_page,
            FIF.SETTING,
            tr("nav.settings"),
            NavigationItemPosition.BOTTOM,
        )
        self._nav_items = [
            (n_lib, "nav.library"),
            (n_stu, "nav.studio"),
            (n_mod, "nav.models"),
            (n_set, "nav.settings"),
        ]

    def _connect_cross_page_signals(self) -> None:
        self.studio_page.project_saved.connect(self.library_page.refresh_projects)
        self.studio_page.back_to_library_requested.connect(self._return_to_library)
        self.library_page.open_project_requested.connect(self._open_from_library)
        self.library_page.new_project_created.connect(self._open_created_project)
        self.library_page.storage_dir_changed.connect(
            lambda _: self.settings_page.refresh_storage_display()
        )
        self.settings_page.library_dir_changed.connect(
            lambda _: self.library_page.refresh_projects()
        )
        self.studio_page.instrument_changed.connect(
            lambda _: self.settings_page.refresh_instrument_display()
        )
        self.settings_page.instrument_changed.connect(self.studio_page.set_midi_instrument)
        self.settings_page.compute_device_changed.connect(
            lambda _: self.studio_page._refresh_status_banner()
        )
        self.models_page.models_changed.connect(lambda: self.studio_page.refresh_engine_choices())
        self.stackedWidget.currentChanged.connect(self._on_page_changed)

    def _on_page_changed(self, _idx: int) -> None:
        if (
            self.stackedWidget.currentWidget() is not self.studio_page
            and self.studio_page.player.is_playing
        ):
            self.studio_page._toggle_play()

    def _return_to_library(self) -> None:
        self.studio_page._stop_play()
        self.studio_page.flush_active_project()
        self.library_page.refresh_projects()
        self.switchTo(self.library_page)

    def _open_from_library(self, project_path: str) -> None:
        self.switchTo(self.studio_page)
        self.studio_page.open_file_path(project_path)

    def _open_created_project(self, proj_file: str, media_path: str, engine_id: str) -> None:
        self.switchTo(self.studio_page)
        self.studio_page.open_created_project(proj_file, media_path, engine_id)

    def _refresh_window_texts(self, _locale: str) -> None:
        self.setWindowTitle(f"{tr('app.name')} — {tr('app.subtitle')}")
        for nav_widget, text_key in self._nav_items:
            if hasattr(nav_widget, "setText"):
                nav_widget.setText(tr(text_key))  # type: ignore[attr-defined]

    def nativeEvent(self, eventType: QByteArray | bytes | bytearray, message: int):
        if sys.platform == "win32":
            hit = _win32_hit_test_resize_border(self, int(message))
            if hit is not None:
                return True, hit
        return super().nativeEvent(eventType, message)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.studio_page.flush_active_project()
        self.studio_page._timer.stop()
        self.studio_page.player.close()
        wait_all_workers(3000)
        super().closeEvent(event)

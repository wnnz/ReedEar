"""Preferences page supporting live no-restart Theme and Language switching."""

from __future__ import annotations

from PySide6.QtWidgets import QVBoxLayout, QWidget
from qfluentwidgets import FluentIcon as FIF

from reedear.config import ConfigStore, LocaleChoice, ThemeChoice
from reedear.i18n import i18n
from reedear.ui.theme import theme_manager
from reedear.ui.widgets import (
    AppButton,
    AppCaptionLabel,
    AppFileDialog,
    AppLineEdit,
    AppScrollArea,
    AppSectionLabel,
    AppSelect,
    AppSettingRow,
    AppSwitch,
    AppTitleLabel,
)


class SettingsPage(AppScrollArea):
    """Live theme, language, octave-folding, lyric, and SoundFont preferences."""

    def __init__(self, store: ConfigStore, parent: QWidget | None = None) -> None:
        super().__init__(parent=parent)
        self.setObjectName("settings_page")
        self._store = store

        container = QWidget(self)
        self.setWidget(container)
        root = QVBoxLayout(container)
        root.setContentsMargins(28, 22, 28, 28)
        root.setSpacing(12)

        root.addWidget(AppTitleLabel("settings.title", parent=container))
        root.addWidget(AppCaptionLabel("settings.subtitle", parent=container))
        self._build_appearance_section(root, container)
        self._build_transcription_section(root, container)
        root.addStretch(1)

    def _build_appearance_section(self, root: QVBoxLayout, container: QWidget) -> None:
        root.addSpacing(6)
        root.addWidget(AppSectionLabel("settings.section.appearance", parent=container))

        self.sel_theme = AppSelect(
            [
                ("light", "settings.theme.light"),
                ("dark", "settings.theme.dark"),
                ("auto", "settings.theme.auto"),
            ],
            parent=container,
        )
        self.sel_theme.set_value(self._store.config.theme)
        self.sel_theme.value_changed.connect(self._on_theme_changed)
        root.addWidget(
            AppSettingRow("settings.theme.label", "settings.theme.desc", self.sel_theme, container)
        )

        self.sel_lang = AppSelect(
            [("zh_CN", "settings.lang.zh_CN"), ("en_US", "settings.lang.en_US")],
            parent=container,
        )
        self.sel_lang.set_value(self._store.config.locale)
        self.sel_lang.value_changed.connect(self._on_lang_changed)
        root.addWidget(
            AppSettingRow("settings.lang.label", "settings.lang.desc", self.sel_lang, container)
        )

    def _build_transcription_section(self, root: QVBoxLayout, container: QWidget) -> None:
        root.addSpacing(8)
        root.addWidget(AppSectionLabel("settings.section.transcription", parent=container))

        self.sw_autofold = AppSwitch(checked=self._store.config.auto_fold_octaves, parent=container)
        self.sw_autofold.checkedChanged.connect(self._on_autofold_changed)
        root.addWidget(
            AppSettingRow(
                "settings.auto_fold.label", "settings.auto_fold.desc", self.sw_autofold, container
            )
        )

        self.sw_lyrics = AppSwitch(checked=self._store.config.extract_lyrics, parent=container)
        self.sw_lyrics.checkedChanged.connect(self._on_lyrics_changed)
        root.addWidget(
            AppSettingRow("settings.lyrics.label", "settings.lyrics.desc", self.sw_lyrics, container)
        )

        sf2_row = AppSettingRow("settings.sf2.label", "settings.sf2.desc", parent=container)
        self.edit_sf2 = AppLineEdit(parent=sf2_row)
        self.edit_sf2.setFixedWidth(220)
        self.edit_sf2.setReadOnly(True)
        self.edit_sf2.setText(self._store.config.soundfont_path)
        btn_browse = AppButton("settings.sf2.browse", icon=FIF.FOLDER, parent=sf2_row)
        btn_clear = AppButton("settings.sf2.clear", parent=sf2_row)
        btn_browse.clicked.connect(self._browse_sf2)
        btn_clear.clicked.connect(self._clear_sf2)
        sf2_row.right_layout.addWidget(self.edit_sf2)
        sf2_row.right_layout.addWidget(btn_browse)
        sf2_row.right_layout.addWidget(btn_clear)
        root.addWidget(sf2_row)

    def _on_theme_changed(self, val: str) -> None:
        choice: ThemeChoice = "dark" if val == "dark" else ("auto" if val == "auto" else "light")
        self._store.config.theme = choice
        self._store.save()
        theme_manager.apply_theme(choice, self._store.config.accent_hex)

    def _on_lang_changed(self, val: str) -> None:
        choice: LocaleChoice = "en_US" if val == "en_US" else "zh_CN"
        self._store.config.locale = choice
        self._store.save()
        i18n.set_locale(choice)

    def _on_autofold_changed(self, checked: bool) -> None:
        self._store.config.auto_fold_octaves = bool(checked)
        self._store.save()

    def _on_lyrics_changed(self, checked: bool) -> None:
        self._store.config.extract_lyrics = bool(checked)
        self._store.save()

    def _browse_sf2(self) -> None:
        path = AppFileDialog.open_file(self, "settings.sf2.browse", "SoundFont (*.sf2 *.sf3)")
        if path:
            self.edit_sf2.setText(path)
            self._store.config.soundfont_path = path
            self._store.save()

    def _clear_sf2(self) -> None:
        self.edit_sf2.setText("")
        self._store.config.soundfont_path = ""
        self._store.save()

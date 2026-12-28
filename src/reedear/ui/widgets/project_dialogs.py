"""Fluent dialogs for creating song projects and confirming destructive/migration actions."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QHBoxLayout, QWidget
from qfluentwidgets import FluentIcon as FIF
from qfluentwidgets import MessageBoxBase

from reedear.i18n import tr
from reedear.ui.widgets.buttons import AppButton
from reedear.ui.widgets.feedback import AppFileDialog
from reedear.ui.widgets.inputs import AppLineEdit, AppSelect
from reedear.ui.widgets.typography import (
    AppBodyLabel,
    AppCaptionLabel,
    AppSectionLabel,
    AppTitleLabel,
)

MEDIA_FILE_FILTER = "Media (*.mp3 *.wav *.flac *.ogg *.m4a *.mp4 *.mkv *.mid *.midi)"


class AppNewProjectDialog(MessageBoxBase):
    """Fluent wizard dialog to create a dedicated single-song project."""

    def __init__(
        self,
        default_harmonica: str,
        default_engine: str,
        parent: QWidget,
        engine_options: list[tuple[str, str]] | None = None,
    ) -> None:
        super().__init__(parent)
        self.viewLayout.addWidget(AppTitleLabel("project.new.title", parent=self))
        self.viewLayout.addWidget(AppCaptionLabel("project.new.desc", parent=self))
        self._init_source_fields()
        self._init_preset_fields(default_harmonica, default_engine, engine_options)

        self.yesButton.setText(tr("project.new.confirm"))
        self.cancelButton.setText(tr("dialog.btn.cancel"))
        self.widget.setMinimumWidth(520)

        self.sel_source.value_changed.connect(self._on_source_changed)
        self.btn_browse.clicked.connect(self._on_browse_media)
        self._on_source_changed(self.sel_source.current_value())

    def _init_source_fields(self) -> None:
        self.viewLayout.addWidget(AppSectionLabel("project.new.source_label", parent=self))
        self.sel_source = AppSelect(
            [
                ("media", "project.new.src_media"),
                ("blank", "project.new.src_blank"),
                ("demo_childhood", "project.new.src_demo1"),
                ("demo_vocal_pop", "project.new.src_demo2"),
                ("demo_anime_waltz", "project.new.src_demo3"),
            ],
            parent=self,
        )
        self.viewLayout.addWidget(self.sel_source)

        self._media_wrap = QWidget(self)
        media_row = QHBoxLayout(self._media_wrap)
        media_row.setContentsMargins(0, 0, 0, 0)
        media_row.setSpacing(8)
        self.edit_media = AppLineEdit("project.new.media_placeholder", parent=self._media_wrap)
        self.btn_browse = AppButton(
            "project.new.browse_media", icon=FIF.FOLDER, parent=self._media_wrap
        )
        media_row.addWidget(self.edit_media, stretch=1)
        media_row.addWidget(self.btn_browse)
        self.viewLayout.addWidget(self._media_wrap)

        self.viewLayout.addWidget(AppSectionLabel("project.new.name_label", parent=self))
        self.edit_name = AppLineEdit("project.new.name_placeholder", parent=self)
        self.viewLayout.addWidget(self.edit_name)

    def _init_preset_fields(
        self,
        default_harmonica: str,
        default_engine: str,
        engine_options: list[tuple[str, str]] | None = None,
    ) -> None:
        opts_row = QHBoxLayout()
        opts_row.setSpacing(10)
        self.sel_harmonica = AppSelect(
            [
                ("chromatic_12", "studio.harmonica.chromatic_12"),
                ("chromatic_14", "studio.harmonica.chromatic_14"),
                ("chromatic_16", "studio.harmonica.chromatic_16"),
                ("tremolo_24", "studio.harmonica.tremolo_24"),
                ("diatonic_10", "studio.harmonica.diatonic_10"),
            ],
            parent=self,
        )
        self.sel_harmonica.set_value(default_harmonica)
        self.sel_engine = AppSelect(
            engine_options
            or [
                ("lite_onnx", "studio.engine.builtin_pyin"),
                ("cqt_skyline", "studio.engine.cqt_skyline"),
            ],
            parent=self,
        )
        self.sel_engine.set_value(default_engine)
        opts_row.addWidget(self.sel_harmonica, stretch=1)
        opts_row.addWidget(self.sel_engine, stretch=1)
        self.viewLayout.addLayout(opts_row)

    def _on_source_changed(self, src: str) -> None:
        is_media = src == "media"
        self._media_wrap.setVisible(is_media)
        self.sel_engine.setEnabled(is_media)

    def _on_browse_media(self) -> None:
        path = AppFileDialog.open_file(self, "dialog.open_media", MEDIA_FILE_FILTER)
        if path:
            self.edit_media.setText(path)
            if not self.edit_name.text().strip():
                self.edit_name.setText(Path(path).stem)

    def project_name(self) -> str:
        if name := self.edit_name.text().strip():
            return name
        if media := self.media_path():
            return Path(media).stem
        return tr("score.untitled")

    def source_mode(self) -> str:
        return self.sel_source.current_value() or "media"

    def media_path(self) -> str:
        return self.edit_media.text().strip() if self.source_mode() == "media" else ""

    def harmonica_preset(self) -> str:
        return self.sel_harmonica.current_value() or "chromatic_12"

    def engine_id(self) -> str:
        return self.sel_engine.current_value() or "lite_onnx"


class AppConfirmDialog(MessageBoxBase):
    """Fluent yes/cancel confirmation dialog for deletion and storage migration."""

    def __init__(
        self,
        title_text: str,
        body_text: str,
        confirm_text: str,
        parent: QWidget,
    ) -> None:
        super().__init__(parent)
        self.viewLayout.addWidget(AppTitleLabel(raw_text=title_text, parent=self))
        self.viewLayout.addWidget(AppBodyLabel(raw_text=body_text, parent=self))
        self.yesButton.setText(confirm_text)
        self.cancelButton.setText(tr("dialog.btn.cancel"))
        self.widget.setMinimumWidth(440)

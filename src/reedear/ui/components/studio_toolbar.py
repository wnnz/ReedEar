"""Top Studio toolbar component with engine selector placed directly before Re-run button."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import FluentIcon as FIF

from reedear.engines.registry import build_engine_selector_options
from reedear.theory.key_detector import KEY_NAMES
from reedear.ui.widgets import (
    AppButton,
    AppCaptionLabel,
    AppCard,
    AppDoubleSpinBox,
    AppPrimaryButton,
    AppSelect,
    AppToggleButton,
    AppToolButton,
)


class StudioToolbar(AppCard):
    """Compact two-row Fluent studio command & musical parameter bar."""

    back_library_clicked = Signal()
    import_clicked = Signal()
    demo_clicked = Signal()
    retranscribe_clicked = Signal()
    auto_range_clicked = Signal()
    save_project_clicked = Signal()
    edit_meta_clicked = Signal()
    shortcuts_clicked = Signal()
    export_format_requested = Signal(str)
    undo_clicked = Signal()
    redo_clicked = Signal()
    zoom_in_clicked = Signal()
    zoom_out_clicked = Signal()
    zoom_reset_clicked = Signal()

    engine_changed = Signal(str)
    voice_changed = Signal(str)
    harmonica_changed = Signal(str)
    notation_changed = Signal(str)
    key_changed = Signal(str)
    meter_changed = Signal(str)
    bpm_changed = Signal(float)
    transpose_requested = Signal(int)
    slide_marks_toggled = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent=parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 8, 12, 8)
        root.setSpacing(6)
        root.addLayout(self._build_action_row())
        root.addLayout(self._build_param_row())

    def minimumSizeHint(self) -> QSize:
        base = super().minimumSizeHint()
        return QSize(min(820, base.width()), base.height())

    def _build_action_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)

        self.btn_library = AppButton("studio.btn.back_library", icon=FIF.BOOK_SHELF, parent=self)
        self.btn_import = AppPrimaryButton(
            "studio.btn.import_media", icon=FIF.FOLDER_ADD, parent=self
        )
        # Engine/Model selector placed directly in front of Re-run ("重扒")
        self.sel_engine = AppSelect(
            [
                ("lite_onnx", "studio.engine.builtin_pyin"),
                ("cqt_skyline", "studio.engine.cqt_skyline"),
            ],
            parent=self,
        )
        self.btn_retrans = AppButton("studio.btn.retranscribe", icon=FIF.SYNC, parent=self)
        self.lbl_voice = AppCaptionLabel(text_key="studio.label.voice", parent=self, word_wrap=False)
        self.sel_voice = AppSelect(is_i18n_keys=False, parent=self)
        self.sel_voice.setMaximumWidth(185)
        self.lbl_voice.setVisible(False)
        self.sel_voice.setVisible(False)
        self.btn_save = AppButton("studio.btn.save_project", icon=FIF.SAVE, parent=self)

        self.btn_demo = AppToolButton(FIF.MUSIC, "studio.btn.demo_score", parent=self)
        self.btn_meta = AppToolButton(FIF.EDIT, "studio.btn.edit_meta", parent=self)

        self.sel_export_fmt = AppSelect(
            [
                ("pdf", "PDF"),
                ("svg", "SVG"),
                ("png", "PNG"),
                ("midi", "MIDI"),
                ("xml", "MusicXML"),
            ],
            is_i18n_keys=False,
            parent=self,
        )
        self.btn_export = AppPrimaryButton("studio.btn.export_run", icon=FIF.SHARE, parent=self)

        for w in (
            self.btn_library,
            self.btn_import,
            self.sel_engine,
            self.btn_retrans,
            self.lbl_voice,
            self.sel_voice,
            self.btn_save,
        ):
            row.addWidget(w)
        row.addStretch(1)
        for w in (self.btn_demo, self.btn_meta):
            row.addWidget(w)
        row.addWidget(self.sel_export_fmt)
        row.addWidget(self.btn_export)
        return row

    def _init_param_controls(self) -> None:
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
        self.btn_range = AppButton("studio.btn.auto_range", icon=FIF.ALIGNMENT, parent=self)
        self.sel_notation = AppSelect(
            [("movable_do", "studio.notation.movable_do"), ("fixed_c", "studio.notation.fixed_c")],
            parent=self,
        )
        self.sel_key = AppSelect(
            [(k, f"1={k}") for k in KEY_NAMES], is_i18n_keys=False, parent=self
        )
        self.sel_meter = AppSelect(
            [("4/4", "4/4"), ("3/4", "3/4"), ("6/8", "6/8")],
            is_i18n_keys=False,
            parent=self,
        )
        self.spin_bpm = AppDoubleSpinBox(minimum=30.0, maximum=240.0, value=78.0, step=0.5, parent=self)
        self.spin_bpm.setDecimals(1)
        self.spin_bpm.setMinimumWidth(118)
        self.btn_tr_down = AppButton(parent=self)
        self.btn_tr_down.setText("-1")
        self.btn_tr_down.setFixedWidth(44)
        self.btn_tr_up = AppButton(parent=self)
        self.btn_tr_up.setText("+1")
        self.btn_tr_up.setFixedWidth(44)
        self.btn_slide = AppToggleButton("studio.btn.slide_marks", parent=self)

        self.btn_undo = AppToolButton(FIF.LEFT_ARROW, "studio.btn.undo", parent=self)
        self.btn_redo = AppToolButton(FIF.RIGHT_ARROW, "studio.btn.redo", parent=self)
        self.btn_zout = AppToolButton(FIF.ZOOM_OUT, "studio.btn.zoom_out", parent=self)
        self.btn_zin = AppToolButton(FIF.ZOOM_IN, "studio.btn.zoom_in", parent=self)
        self.btn_zrst = AppToolButton(FIF.FIT_PAGE, "studio.btn.zoom_reset", parent=self)
        self.btn_help = AppToolButton(FIF.HELP, "studio.btn.shortcuts", parent=self)

    def _build_param_row(self) -> QHBoxLayout:
        self._init_param_controls()
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        for ctrl in (
            self.sel_harmonica,
            self.btn_range,
            self.sel_notation,
            self.sel_key,
            self.sel_meter,
        ):
            row.addWidget(ctrl)
        row.addWidget(AppCaptionLabel(text_key="studio.label.bpm", parent=self, word_wrap=False))
        row.addWidget(self.spin_bpm)
        row.addWidget(self.btn_tr_down)
        row.addWidget(self.btn_tr_up)
        row.addWidget(self.btn_slide)
        row.addStretch(1)
        for w in (
            self.btn_undo,
            self.btn_redo,
            self.btn_zout,
            self.btn_zin,
            self.btn_zrst,
            self.btn_help,
        ):
            row.addWidget(w)

        self._wire_all_signals()
        return row

    def _wire_all_signals(self) -> None:
        self.btn_library.clicked.connect(self.back_library_clicked.emit)
        self.btn_import.clicked.connect(self.import_clicked.emit)
        self.btn_demo.clicked.connect(self.demo_clicked.emit)
        self.btn_retrans.clicked.connect(self.retranscribe_clicked.emit)
        self.btn_range.clicked.connect(self.auto_range_clicked.emit)
        self.btn_save.clicked.connect(self.save_project_clicked.emit)
        self.btn_meta.clicked.connect(self.edit_meta_clicked.emit)
        self.btn_undo.clicked.connect(self.undo_clicked.emit)
        self.btn_redo.clicked.connect(self.redo_clicked.emit)
        self.btn_zin.clicked.connect(self.zoom_in_clicked.emit)
        self.btn_zout.clicked.connect(self.zoom_out_clicked.emit)
        self.btn_zrst.clicked.connect(self.zoom_reset_clicked.emit)
        self.btn_help.clicked.connect(self.shortcuts_clicked.emit)
        self.btn_export.clicked.connect(
            lambda: self.export_format_requested.emit(self.sel_export_fmt.current_value() or "pdf")
        )
        self.sel_engine.value_changed.connect(self.engine_changed.emit)
        self.sel_voice.value_changed.connect(self.voice_changed.emit)
        self.sel_harmonica.value_changed.connect(self.harmonica_changed.emit)
        self.sel_notation.value_changed.connect(self.notation_changed.emit)
        self.sel_key.value_changed.connect(self.key_changed.emit)
        self.sel_meter.value_changed.connect(self.meter_changed.emit)
        self.spin_bpm.valueChanged.connect(self.bpm_changed.emit)
        self.btn_tr_down.clicked.connect(lambda: self.transpose_requested.emit(-1))
        self.btn_tr_up.clicked.connect(lambda: self.transpose_requested.emit(1))
        self.btn_slide.clicked.connect(self.slide_marks_toggled.emit)

    def refresh_engine_options(self, models_dir: Path, preferred: str = "") -> None:
        """Rebuild model/engine dropdown options dynamically from downloaded weights."""
        cur = preferred or self.sel_engine.current_value()
        opts = build_engine_selector_options(models_dir)
        self.sel_engine.set_options(opts, is_i18n_keys=True)
        if cur:
            self.sel_engine.set_value(cur)
        self.sel_engine.setMaximumWidth(240)
        self.sel_engine.setToolTip(self.sel_engine.currentText())

    def set_available_voices(
        self,
        voice_options: list[tuple[str, str]],
        active_id: str = "",
    ) -> None:
        """Show and populate whole-score melody voice selector when multiple voices exist."""
        visible = len(voice_options) > 1
        self.lbl_voice.setVisible(visible)
        self.sel_voice.setVisible(visible)
        self.sel_voice.blockSignals(True)
        try:
            self.sel_voice.set_options(voice_options, is_i18n_keys=False)
            if active_id:
                self.sel_voice.set_value(active_id)
        finally:
            self.sel_voice.blockSignals(False)
        self.sel_voice.setToolTip(self.sel_voice.currentText())

"""Top Studio toolbar component built exclusively with App* widgets."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import FluentIcon as FIF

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
    """Two-row Fluent studio command & musical parameter bar."""

    import_clicked = Signal()
    demo_clicked = Signal()
    retranscribe_clicked = Signal()
    auto_range_clicked = Signal()
    save_project_clicked = Signal()
    edit_meta_clicked = Signal()
    shortcuts_clicked = Signal()
    export_pdf_clicked = Signal()
    export_svg_clicked = Signal()
    export_png_clicked = Signal()
    export_midi_clicked = Signal()
    export_xml_clicked = Signal()
    undo_clicked = Signal()
    redo_clicked = Signal()
    zoom_in_clicked = Signal()
    zoom_out_clicked = Signal()
    zoom_reset_clicked = Signal()

    engine_changed = Signal(str)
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
        root.setContentsMargins(14, 10, 14, 10)
        root.setSpacing(8)
        root.addLayout(self._build_action_row())
        root.addLayout(self._build_param_row())

    def _build_action_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(5)

        self.btn_import = AppPrimaryButton("studio.btn.import_media", icon=FIF.FOLDER_ADD, parent=self)
        self.btn_demo = AppButton("studio.btn.demo_score", icon=FIF.MUSIC, parent=self)
        self.btn_retrans = AppButton("studio.btn.retranscribe", icon=FIF.SYNC, parent=self)
        self.btn_range = AppButton("studio.btn.auto_range", icon=FIF.ALIGNMENT, parent=self)
        self.btn_save = AppButton("studio.btn.save_project", icon=FIF.SAVE, parent=self)

        self.btn_meta = AppToolButton(FIF.EDIT, "studio.btn.edit_meta", parent=self)
        self.btn_undo = AppToolButton(FIF.LEFT_ARROW, "studio.btn.undo", parent=self)
        self.btn_redo = AppToolButton(FIF.RIGHT_ARROW, "studio.btn.redo", parent=self)
        self.btn_zin = AppToolButton(FIF.ZOOM_IN, "studio.btn.zoom_in", parent=self)
        self.btn_zout = AppToolButton(FIF.ZOOM_OUT, "studio.btn.zoom_out", parent=self)
        self.btn_zrst = AppToolButton(FIF.FIT_PAGE, "studio.btn.zoom_reset", parent=self)
        self.btn_help = AppToolButton(FIF.HELP, "studio.btn.shortcuts", parent=self)

        self.btn_pdf = AppPrimaryButton("studio.btn.export_pdf", icon=FIF.DOCUMENT, parent=self)
        self.btn_svg = AppButton("studio.btn.export_svg", parent=self)
        self.btn_png = AppButton("studio.btn.export_png", parent=self)
        self.btn_midi = AppButton("studio.btn.export_midi", parent=self)
        self.btn_xml = AppButton("studio.btn.export_xml", parent=self)

        for w in (self.btn_import, self.btn_demo, self.btn_retrans, self.btn_range, self.btn_save):
            row.addWidget(w)
        row.addStretch(1)
        for w in (
            self.btn_meta,
            self.btn_undo,
            self.btn_redo,
            self.btn_zout,
            self.btn_zin,
            self.btn_zrst,
            self.btn_help,
        ):
            row.addWidget(w)
        for w in (self.btn_pdf, self.btn_svg, self.btn_png, self.btn_midi, self.btn_xml):
            row.addWidget(w)

        self._wire_action_signals()
        return row

    def _wire_action_signals(self) -> None:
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
        self.btn_pdf.clicked.connect(self.export_pdf_clicked.emit)
        self.btn_svg.clicked.connect(self.export_svg_clicked.emit)
        self.btn_png.clicked.connect(self.export_png_clicked.emit)
        self.btn_midi.clicked.connect(self.export_midi_clicked.emit)
        self.btn_xml.clicked.connect(self.export_xml_clicked.emit)

    def _init_param_controls(self) -> None:
        self.sel_engine = AppSelect(
            [
                ("lite_onnx", "studio.engine.lite_onnx"),
                ("vocal_pop", "studio.engine.vocal_pop"),
                ("anime_bgm", "studio.engine.anime_bgm"),
            ],
            parent=self,
        )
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
        self.sel_notation = AppSelect(
            [("movable_do", "studio.notation.movable_do"), ("fixed_c", "studio.notation.fixed_c")],
            parent=self,
        )
        self.sel_key = AppSelect([(k, f"1={k}") for k in KEY_NAMES], is_i18n_keys=False, parent=self)
        self.sel_meter = AppSelect(
            [("4/4", "4/4"), ("3/4", "3/4"), ("6/8", "6/8")], is_i18n_keys=False, parent=self
        )
        self.spin_bpm = AppDoubleSpinBox(minimum=30.0, maximum=240.0, value=78.0, parent=self)
        self.spin_bpm.setFixedWidth(138)
        self.btn_tr_down = AppButton(parent=self)
        self.btn_tr_down.setText("-1")
        self.btn_tr_up = AppButton(parent=self)
        self.btn_tr_up.setText("+1")
        self.btn_slide = AppToggleButton("studio.btn.slide_marks", parent=self)

    def _build_param_row(self) -> QHBoxLayout:
        self._init_param_controls()
        row = QHBoxLayout()
        row.setSpacing(7)
        pairs = [
            ("studio.label.engine", self.sel_engine),
            ("studio.label.harmonica", self.sel_harmonica),
            ("studio.label.notation", self.sel_notation),
            ("studio.label.key", self.sel_key),
            ("studio.label.meter", self.sel_meter),
            ("studio.label.bpm", self.spin_bpm),
        ]
        for label_key, ctrl in pairs:
            row.addWidget(AppCaptionLabel(text_key=label_key, parent=self, word_wrap=False))
            row.addWidget(ctrl)

        row.addWidget(AppCaptionLabel(text_key="studio.label.transpose", parent=self, word_wrap=False))
        row.addWidget(self.btn_tr_down)
        row.addWidget(self.btn_tr_up)
        row.addWidget(self.btn_slide)
        row.addStretch(1)

        self.sel_engine.value_changed.connect(self.engine_changed.emit)
        self.sel_harmonica.value_changed.connect(self.harmonica_changed.emit)
        self.sel_notation.value_changed.connect(self.notation_changed.emit)
        self.sel_key.value_changed.connect(self.key_changed.emit)
        self.sel_meter.value_changed.connect(self.meter_changed.emit)
        self.spin_bpm.valueChanged.connect(self.bpm_changed.emit)
        self.btn_tr_down.clicked.connect(lambda: self.transpose_requested.emit(-1))
        self.btn_tr_up.clicked.connect(lambda: self.transpose_requested.emit(1))
        self.btn_slide.clicked.connect(self.slide_marks_toggled.emit)
        return row

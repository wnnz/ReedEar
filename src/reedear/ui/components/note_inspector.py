"""Note inspector & harmonica range diagnosis bar using exclusively App* widgets."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from reedear.models.score import ScoreNote
from reedear.theory.harmonica_range import RangeDiagnosis
from reedear.ui.widgets import (
    AppButton,
    AppCaptionLabel,
    AppCard,
    AppLineEdit,
    AppSectionLabel,
    AppSelect,
)


class NoteInspectorBar(AppCard):
    """Quick pitch/octave/rest/lyric/stem editor and harmonica range status strip."""

    pitch_shift_clicked = Signal(int)
    rest_clicked = Signal()
    lyric_submitted = Signal(str)
    stem_switch_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent=parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 8, 14, 8)
        root.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(12)
        self.lbl_title = AppSectionLabel(text_key="studio.inspector.title", parent=self)
        self.lbl_sel = AppCaptionLabel(text_key="studio.inspector.no_selection", parent=self)
        self.lbl_range = AppCaptionLabel(text_key="studio.inspector.range_ok", parent=self)
        top.addWidget(self.lbl_title)
        top.addWidget(self.lbl_sel, stretch=1)
        top.addWidget(self.lbl_range)
        root.addLayout(top)

        btns = QHBoxLayout()
        btns.setSpacing(6)
        self.btn_p_up = AppButton("studio.inspector.pitch_up", parent=self)
        self.btn_p_dn = AppButton("studio.inspector.pitch_down", parent=self)
        self.btn_o_up = AppButton("studio.inspector.oct_up", parent=self)
        self.btn_o_dn = AppButton("studio.inspector.oct_down", parent=self)
        self.btn_rest = AppButton("studio.inspector.to_rest", parent=self)

        self.edit_lyric = AppLineEdit("studio.inspector.lyric_placeholder", parent=self)
        self.edit_lyric.setFixedWidth(160)
        self.btn_lyric = AppButton("studio.inspector.apply_lyric", parent=self)

        self.lbl_stem = AppCaptionLabel(text_key="studio.inspector.stem_switch", parent=self)
        self.sel_stem = AppSelect(is_i18n_keys=False, parent=self)
        self.sel_stem.setMinimumWidth(130)

        for b in (self.btn_p_up, self.btn_p_dn, self.btn_o_up, self.btn_o_dn, self.btn_rest):
            btns.addWidget(b)
        btns.addSpacing(10)
        btns.addWidget(self.edit_lyric)
        btns.addWidget(self.btn_lyric)
        btns.addStretch(1)
        btns.addWidget(self.lbl_stem)
        btns.addWidget(self.sel_stem)
        root.addLayout(btns)

        self.btn_p_up.clicked.connect(lambda: self.pitch_shift_clicked.emit(1))
        self.btn_p_dn.clicked.connect(lambda: self.pitch_shift_clicked.emit(-1))
        self.btn_o_up.clicked.connect(lambda: self.pitch_shift_clicked.emit(12))
        self.btn_o_dn.clicked.connect(lambda: self.pitch_shift_clicked.emit(-12))
        self.btn_rest.clicked.connect(self.rest_clicked.emit)
        self.btn_lyric.clicked.connect(lambda: self.lyric_submitted.emit(self.edit_lyric.text()))
        self.edit_lyric.returnPressed.connect(lambda: self.lyric_submitted.emit(self.edit_lyric.text()))
        self.sel_stem.value_changed.connect(self._on_stem_picked)
        self.set_available_stems([])
        self.update_selection([])

    def _on_stem_picked(self, val: str) -> None:
        if val:
            self.stem_switch_requested.emit(val)

    def set_available_stems(self, stem_names: list[str]) -> None:
        visible = len(stem_names) > 1
        self.lbl_stem.setVisible(visible)
        self.sel_stem.setVisible(visible)
        self.sel_stem.set_options([(s, s) for s in stem_names], is_i18n_keys=False)

    def update_range_diagnosis(self, diag: RangeDiagnosis) -> None:
        if diag.is_clean:
            self.lbl_range.set_text_key("studio.inspector.range_ok")
        else:
            self.lbl_range.set_text_key(
                "studio.inspector.range_warn",
                low=diag.low_count,
                high=diag.high_count,
                shift=diag.recommended_shift,
            )

    def update_selection(self, selected: list[tuple[int, ScoreNote]]) -> None:
        has_any = len(selected) > 0
        for b in (self.btn_p_up, self.btn_p_dn, self.btn_o_up, self.btn_o_dn, self.btn_rest):
            b.setEnabled(has_any)
        self.edit_lyric.setEnabled(len(selected) == 1)
        self.btn_lyric.setEnabled(len(selected) == 1)
        self.sel_stem.setEnabled(has_any)

        if not selected:
            self.lbl_sel.set_text_key("studio.inspector.no_selection")
            self.edit_lyric.setText("")
        elif len(selected) == 1:
            m_idx, note = selected[0]
            self.lbl_sel.set_text_key(
                "studio.inspector.selected_one",
                measure=m_idx + 1,
                token=note.display_token(),
                midi=note.midi_pitch if note.midi_pitch is not None else "-",
            )
            self.edit_lyric.setText(note.lyric)
        else:
            self.lbl_sel.set_text_key("studio.inspector.selected_many", count=len(selected))
            self.edit_lyric.setText("")

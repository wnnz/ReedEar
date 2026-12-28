"""Note inspector & harmonica range diagnosis bar using exclusively App* widgets."""

from __future__ import annotations

from PySide6.QtCore import QSize, Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import FluentIcon as FIF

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
    """Balanced two-row pitch/octave/rhythm/tie/lyric/stem editor and range status strip."""

    degree_clicked = Signal(int)
    pitch_shift_clicked = Signal(int)
    rest_clicked = Signal()
    split_clicked = Signal()
    merge_clicked = Signal()
    tie_clicked = Signal()
    lyric_submitted = Signal(str)
    bulk_lyrics_clicked = Signal()
    stem_switch_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent=parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 8, 12, 8)
        root.setSpacing(6)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(8)
        self.lbl_title = AppSectionLabel(text_key="studio.inspector.title", parent=self)
        self.lbl_sel = AppCaptionLabel(
            text_key="studio.inspector.no_selection",
            parent=self,
            word_wrap=False,
            shrinkable=True,
        )
        self.lbl_range = AppCaptionLabel(
            text_key="studio.inspector.range_ok", parent=self, word_wrap=False
        )
        self.lbl_stem = AppCaptionLabel(
            text_key="studio.inspector.stem_switch", parent=self, word_wrap=False
        )
        self.sel_stem = AppSelect(is_i18n_keys=False, parent=self)
        self.sel_stem.setMinimumWidth(135)
        self.btn_bulk_lyric = AppButton(
            "studio.inspector.bulk_lyric", icon=FIF.EDIT, parent=self
        )

        top.addWidget(self.lbl_title)
        top.addWidget(self.lbl_sel, stretch=1)
        top.addWidget(self.lbl_range)
        top.addWidget(self.lbl_stem)
        top.addWidget(self.sel_stem)
        top.addWidget(self.btn_bulk_lyric)
        root.addLayout(top)
        root.addLayout(self._build_controls_row())

        self._wire_signals()
        self.set_available_stems([])
        self.update_selection([])

    def minimumSizeHint(self) -> QSize:
        base = super().minimumSizeHint()
        return QSize(min(820, base.width()), base.height())

    def _build_controls_row(self) -> QHBoxLayout:
        btns = QHBoxLayout()
        btns.setContentsMargins(0, 0, 0, 0)
        btns.setSpacing(4)
        self._deg_btns: list[AppButton] = []
        for deg in range(1, 8):
            db = AppButton(parent=self)
            db.setText(str(deg))
            db.setFixedWidth(30)
            db.clicked.connect(lambda _=False, d=deg: self.degree_clicked.emit(d))
            self._deg_btns.append(db)
            btns.addWidget(db)
        btns.addSpacing(4)
        self.btn_p_up = AppButton("studio.inspector.pitch_up", parent=self)
        self.btn_p_dn = AppButton("studio.inspector.pitch_down", parent=self)
        self.btn_o_up = AppButton("studio.inspector.oct_up", parent=self)
        self.btn_o_dn = AppButton("studio.inspector.oct_down", parent=self)
        self.btn_split = AppButton("studio.inspector.split", parent=self)
        self.btn_merge = AppButton("studio.inspector.merge", parent=self)
        self.btn_tie = AppButton("studio.inspector.tie", parent=self)
        self.btn_rest = AppButton("studio.inspector.to_rest", parent=self)

        self.edit_lyric = AppLineEdit("studio.inspector.lyric_placeholder", parent=self)
        self.edit_lyric.setFixedWidth(120)
        self.btn_lyric = AppButton("studio.inspector.apply_lyric", parent=self)

        for b in (
            self.btn_p_up,
            self.btn_p_dn,
            self.btn_o_up,
            self.btn_o_dn,
            self.btn_split,
            self.btn_merge,
            self.btn_tie,
            self.btn_rest,
        ):
            btns.addWidget(b)
        btns.addSpacing(6)
        btns.addWidget(self.edit_lyric)
        btns.addWidget(self.btn_lyric)
        btns.addStretch(1)
        return btns

    def _wire_signals(self) -> None:
        self.btn_p_up.clicked.connect(lambda: self.pitch_shift_clicked.emit(1))
        self.btn_p_dn.clicked.connect(lambda: self.pitch_shift_clicked.emit(-1))
        self.btn_o_up.clicked.connect(lambda: self.pitch_shift_clicked.emit(12))
        self.btn_o_dn.clicked.connect(lambda: self.pitch_shift_clicked.emit(-12))
        self.btn_split.clicked.connect(self.split_clicked.emit)
        self.btn_merge.clicked.connect(self.merge_clicked.emit)
        self.btn_tie.clicked.connect(self.tie_clicked.emit)
        self.btn_rest.clicked.connect(self.rest_clicked.emit)
        self.btn_lyric.clicked.connect(lambda: self.lyric_submitted.emit(self.edit_lyric.text()))
        self.edit_lyric.returnPressed.connect(
            lambda: self.lyric_submitted.emit(self.edit_lyric.text())
        )
        self.btn_bulk_lyric.clicked.connect(self.bulk_lyrics_clicked.emit)
        self.sel_stem.value_changed.connect(self._on_stem_picked)

    def _on_stem_picked(self, val: str) -> None:
        if val:
            self.stem_switch_requested.emit(val)

    def set_available_stems(self, stem_options: list[tuple[str, str]] | list[str]) -> None:
        pairs = [
            (item if isinstance(item, tuple) else (item, item))
            for item in stem_options
        ]
        visible = len(pairs) > 1
        self.lbl_stem.setVisible(visible)
        self.sel_stem.setVisible(visible)
        self.sel_stem.blockSignals(True)
        try:
            self.sel_stem.set_options(pairs, is_i18n_keys=False)
        finally:
            self.sel_stem.blockSignals(False)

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
        is_one = len(selected) == 1
        for db in self._deg_btns:
            db.setEnabled(has_any)
        for b in (self.btn_p_up, self.btn_p_dn, self.btn_o_up, self.btn_o_dn, self.btn_rest):
            b.setEnabled(has_any)
        self.btn_split.setEnabled(is_one and selected[0][1].duration_ticks >= 4)
        self.btn_merge.setEnabled(has_any)
        self.btn_tie.setEnabled(is_one and not selected[0][1].is_rest)
        self.edit_lyric.setEnabled(is_one)
        self.btn_lyric.setEnabled(is_one)
        self.sel_stem.setEnabled(has_any)

        if not selected:
            self.lbl_sel.set_text_key("studio.inspector.no_selection")
            self.edit_lyric.setText("")
        elif is_one:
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

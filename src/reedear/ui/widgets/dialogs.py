"""Fluent modal dialogs (Bulk Lyrics / LRC Importer, Header Metadata Editor, Shortcuts Guide)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QWidget
from qfluentwidgets import FluentIcon as FIF
from qfluentwidgets import MessageBoxBase, PlainTextEdit

from reedear.i18n import tr
from reedear.theory.score_editor import tokenize_lyrics_text
from reedear.ui.widgets.buttons import AppButton
from reedear.ui.widgets.feedback import AppFileDialog
from reedear.ui.widgets.inputs import AppLineEdit
from reedear.ui.widgets.typography import (
    AppBodyLabel,
    AppCaptionLabel,
    AppSectionLabel,
    AppTitleLabel,
)


class AppLyricsDialog(MessageBoxBase):
    """Fluent dialog for pasting bulk CJK/English lyrics or importing an external .lrc/.txt file."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.title_lbl = AppTitleLabel("dialog.lyrics.title", parent=self)
        self.desc_lbl = AppCaptionLabel("dialog.lyrics.desc", parent=self)

        top_bar = QHBoxLayout()
        self.btn_load_lrc = AppButton("dialog.lyrics.load_lrc", icon=FIF.DOCUMENT, parent=self)
        self.lbl_count = AppCaptionLabel(raw_text="", parent=self, word_wrap=False)
        top_bar.addWidget(self.btn_load_lrc)
        top_bar.addStretch(1)
        top_bar.addWidget(self.lbl_count)

        self.editor = PlainTextEdit(self)
        self.editor.setPlaceholderText(tr("dialog.lyrics.placeholder"))
        self.editor.setMinimumSize(520, 200)

        self.viewLayout.addWidget(self.title_lbl)
        self.viewLayout.addWidget(self.desc_lbl)
        self.viewLayout.addLayout(top_bar)
        self.viewLayout.addWidget(self.editor)

        self.yesButton.setText(tr("dialog.btn.apply"))
        self.cancelButton.setText(tr("dialog.btn.cancel"))
        self.widget.setMinimumWidth(560)

        self.btn_load_lrc.clicked.connect(self._on_pick_file)
        self.editor.textChanged.connect(self._update_count)
        self._update_count()

    def _on_pick_file(self) -> None:
        path = AppFileDialog.open_file(
            self, "dialog.lyrics.load_lrc", "Lyrics (*.lrc *.txt *.*)"
        )
        if path and Path(path).exists():
            try:
                content = Path(path).read_text(encoding="utf-8", errors="replace")
                self.editor.setPlainText(content)
            except OSError:
                return

    def _update_count(self) -> None:
        cnt = len(tokenize_lyrics_text(self.editor.toPlainText()))
        self.lbl_count.set_raw_text(tr("dialog.lyrics.count", count=cnt))

    def lyrics_text(self) -> str:
        return self.editor.toPlainText()


class AppHeaderMetaDialog(MessageBoxBase):
    """Fluent inline dialog for editing Score Title and Arranger Credit."""

    def __init__(self, title: str, credit: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.viewLayout.addWidget(AppTitleLabel("dialog.meta.title", parent=self))
        self.viewLayout.addWidget(AppSectionLabel("dialog.meta.score_title", parent=self))
        self.edit_title = AppLineEdit(parent=self)
        self.edit_title.setText(title)
        self.viewLayout.addWidget(self.edit_title)

        self.viewLayout.addWidget(AppSectionLabel("dialog.meta.credit", parent=self))
        self.edit_credit = AppLineEdit(parent=self)
        self.edit_credit.setText(credit)
        self.viewLayout.addWidget(self.edit_credit)

        self.yesButton.setText(tr("dialog.btn.apply"))
        self.cancelButton.setText(tr("dialog.btn.cancel"))
        self.widget.setMinimumWidth(440)


class AppShortcutsDialog(MessageBoxBase):
    """Fluent cheat-sheet dialog summarizing all keyboard and canvas gestures."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.viewLayout.addWidget(AppTitleLabel("dialog.shortcuts.title", parent=self))
        grid = QGridLayout()
        grid.setHorizontalSpacing(22)
        grid.setVerticalSpacing(8)
        items = [
            ("← / → (Shift+← / →)", "dialog.sc.nav"),
            ("1 – 7", "dialog.sc.degree"),
            ("0 / Del / Backspace", "dialog.sc.rest"),
            ("↑ / ↓", "dialog.sc.semitone"),
            ("Shift + ↑ / ↓", "dialog.sc.octave"),
            ("S  /  [", "dialog.sc.split"),
            ("M  /  ]", "dialog.sc.merge"),
            ("T", "dialog.sc.tie"),
            ("L", "dialog.sc.loop"),
            ("Space", "dialog.sc.play"),
            ("Ctrl + Z / Ctrl + Y", "dialog.sc.undo"),
            ("Ctrl + Wheel", "dialog.sc.zoom"),
        ]
        for row_idx, (keys_txt, desc_key) in enumerate(items):
            grid.addWidget(AppSectionLabel(raw_text=keys_txt, parent=self), row_idx, 0)
            grid.addWidget(AppBodyLabel(text_key=desc_key, parent=self), row_idx, 1)

        self.viewLayout.addLayout(grid)
        self.yesButton.setText(tr("dialog.btn.close"))
        self.cancelButton.hide()
        self.widget.setMinimumWidth(500)

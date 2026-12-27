"""Interactive Digital Jianpu QGraphicsView with multi-page rendering, selection, and playhead."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPen,
    QUndoStack,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsLineItem,
    QGraphicsScene,
    QGraphicsView,
    QStyleOptionGraphicsItem,
    QWidget,
)

from reedear.models.raw import RawNoteEvent
from reedear.models.score import ScoreDocument, ScoreNote
from reedear.ui.canvas.layout_engine import compute_score_layout
from reedear.ui.canvas.layout_types import PageBox, ScoreLayoutResult
from reedear.ui.canvas.painter import paint_score_page
from reedear.ui.canvas.undo_commands import (
    EditNoteLyricCommand,
    SetNotesRestCommand,
    ShiftNotesPitchCommand,
    SwitchMeasuresStemCommand,
)
from reedear.ui.theme import CanvasPalette, theme_manager

PAGE_GAP = 32.0


class _ScorePageItem(QGraphicsItem):
    """Single vector score page rendered inside QGraphicsScene."""

    def __init__(self, doc: ScoreDocument, page: PageBox, total: int, selected: set[str]) -> None:
        super().__init__()
        self._doc, self._page, self._total, self._selected = doc, page, total, selected

    def boundingRect(self) -> QRectF:
        return QRectF(0.0, 0.0, self._page.width, self._page.height)

    def paint(
        self, painter: QPainter, _opt: QStyleOptionGraphicsItem, _w: QWidget | None = None
    ) -> None:
        pal = theme_manager.palette
        paint_score_page(
            painter, self._doc, self._page, pal, self._selected, show_range_warn=True, total_pages=self._total
        )
        painter.setPen(QPen(QColor(pal.border), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(0.5, 0.5, self._page.width - 1.0, self._page.height - 1.0))


class JianpuScoreView(QGraphicsView):
    """HiDPI vector Jianpu canvas supporting click/drag selection, undo/redo, and 60Hz playhead."""

    selection_changed = Signal(list)
    note_audition_requested = Signal(int)
    score_modified = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent=parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.undo_stack = QUndoStack(self)
        self._doc: ScoreDocument | None = None
        self._layout: ScoreLayoutResult | None = None
        self._selected_ids: set[str] = set()
        self._page_y_offsets: list[float] = []
        self._zoom = 1.0
        self._drag_origin: QPointF | None = None
        self._playhead = QGraphicsLineItem()
        self._playhead.setZValue(50.0)
        self._playhead.setVisible(False)
        self._scene.addItem(self._playhead)

        self.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
        )
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        theme_manager.theme_changed.connect(self._on_theme_changed)
        self._apply_surface_bg(theme_manager.palette)

    def _apply_surface_bg(self, palette: CanvasPalette) -> None:
        self._scene.setBackgroundBrush(QBrush(QColor(palette.surface_bg)))
        pen = QPen(QColor(palette.playhead), 2.2)
        self._playhead.setPen(pen)

    def _on_theme_changed(self, palette: CanvasPalette) -> None:
        self._apply_surface_bg(palette)
        self._scene.update()

    def set_document(self, doc: ScoreDocument, clear_undo: bool = True) -> None:
        self._doc = doc
        self._selected_ids.clear()
        if clear_undo:
            self.undo_stack.clear()
        self.rebuild_layout()
        self.selection_changed.emit([])

    @property
    def document(self) -> ScoreDocument | None:
        return self._doc

    def rebuild_layout(self) -> None:
        self._scene.removeItem(self._playhead)
        self._scene.clear()
        self._scene.addItem(self._playhead)
        self._playhead.setVisible(False)
        self._page_y_offsets.clear()

        if self._doc is None:
            return
        self._layout = compute_score_layout(self._doc)
        y_off = 24.0
        total_p = len(self._layout.pages)
        max_w = 960.0
        for page in self._layout.pages:
            self._page_y_offsets.append(y_off)
            item = _ScorePageItem(self._doc, page, total_p, self._selected_ids)
            item.setPos(24.0, y_off)
            self._scene.addItem(item)
            y_off += page.height + PAGE_GAP
            max_w = max(max_w, page.width + 48.0)
        self._scene.setSceneRect(0.0, 0.0, max_w, y_off)
        self._scene.update()

    def selected_notes(self) -> list[tuple[int, ScoreNote]]:
        if self._doc is None or not self._selected_ids:
            return []
        return [
            (m_idx, note)
            for m_idx, note in self._doc.all_notes()
            if note.note_id in self._selected_ids
        ]

    def selected_measure_indices(self) -> set[int]:
        return {m_idx for m_idx, _ in self.selected_notes()}

    def _hit_test_scene_rect(self, rect: QRectF) -> set[str]:
        if self._layout is None:
            return set()
        found: set[str] = set()
        for page_idx, page in enumerate(self._layout.pages):
            py = self._page_y_offsets[page_idx]
            for row in page.rows:
                for g in row.glyphs:
                    if g.is_sustain_dash:
                        continue
                    hx, hy, hw, hh = g.hit_rect
                    g_rect = QRectF(24.0 + hx, py + hy, hw, hh)
                    if rect.intersects(g_rect):
                        found.add(g.note_id)
        return found

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_origin = self.mapToScene(event.position().toPoint())
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        super().mouseReleaseEvent(event)
        if event.button() != Qt.MouseButton.LeftButton or self._drag_origin is None:
            return
        end_pt = self.mapToScene(event.position().toPoint())
        dist = (end_pt - self._drag_origin).manhattanLength()
        if dist < 6.0:
            pt_rect = QRectF(end_pt.x() - 3.0, end_pt.y() - 3.0, 6.0, 6.0)
            hits = self._hit_test_scene_rect(pt_rect)
            if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                self._selected_ids ^= hits
            else:
                self._selected_ids.clear()
                self._selected_ids.update(hits)
        else:
            sel_rect = QRectF(self._drag_origin, end_pt).normalized()
            self._selected_ids.clear()
            self._selected_ids.update(self._hit_test_scene_rect(sel_rect))

        self._drag_origin = None
        self._scene.update()
        sel_notes = self.selected_notes()
        self.selection_changed.emit(sel_notes)
        if len(sel_notes) == 1 and sel_notes[0][1].midi_pitch is not None:
            self.note_audition_requested.emit(int(sel_notes[0][1].midi_pitch))

    def _on_edit_applied(self) -> None:
        self.rebuild_layout()
        sel_notes = self.selected_notes()
        self.selection_changed.emit(sel_notes)
        if len(sel_notes) == 1 and sel_notes[0][1].midi_pitch is not None:
            self.note_audition_requested.emit(int(sel_notes[0][1].midi_pitch))
        self.score_modified.emit()

    def shift_selected_pitch(self, delta_semitones: int) -> None:
        if self._doc and self._selected_ids:
            self.undo_stack.push(
                ShiftNotesPitchCommand(self._doc, self._selected_ids, delta_semitones, self._on_edit_applied)
            )

    def set_selected_rest(self) -> None:
        if self._doc and self._selected_ids:
            self.undo_stack.push(
                SetNotesRestCommand(self._doc, self._selected_ids, self._on_edit_applied)
            )

    def update_selected_lyric(self, lyric: str) -> None:
        sel = self.selected_notes()
        if self._doc and len(sel) == 1:
            self.undo_stack.push(
                EditNoteLyricCommand(self._doc, sel[0][1].note_id, lyric, self._on_edit_applied)
            )

    def switch_selected_measures_stem(self, stem_notes: list[RawNoteEvent]) -> None:
        m_idxs = self.selected_measure_indices()
        if self._doc and m_idxs and stem_notes:
            self.undo_stack.push(
                SwitchMeasuresStemCommand(self._doc, m_idxs, stem_notes, self._on_edit_applied)
            )

    def set_playhead_time(self, time_sec: float, visible: bool = True) -> None:
        if not visible or self._doc is None or self._layout is None:
            self._playhead.setVisible(False)
            return
        m_idx, tick_in_m = self._doc.seconds_to_position(time_sec)
        entry = self._layout.measure_lookup.get(m_idx)
        if entry is None:
            self._playhead.setVisible(False)
            return
        p_idx, mbox = entry
        py = self._page_y_offsets[p_idx]
        ratio = min(1.0, max(0.0, tick_in_m / max(1, self._doc.bar_ticks)))
        x_pos = 24.0 + mbox.x_left + 12.0 + ratio * max(10.0, (mbox.x_right - mbox.x_left - 24.0))
        self._playhead.setLine(x_pos, py + mbox.y_top - 4.0, x_pos, py + mbox.y_bottom + 4.0)
        self._playhead.setVisible(True)
        self.ensureVisible(QRectF(x_pos - 20.0, py + mbox.y_top - 30.0, 40.0, 120.0), 40, 60)

    def zoom_by(self, factor: float) -> None:
        new_z = max(0.55, min(2.4, self._zoom * factor))
        ratio = new_z / self._zoom
        self._zoom = new_z
        self.scale(ratio, ratio)

    def reset_zoom(self) -> None:
        self.resetTransform()
        self._zoom = 1.0

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom_by(1.12 if event.angleDelta().y() > 0 else (1.0 / 1.12))
            event.accept()
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        mods = event.modifiers()
        if mods & Qt.KeyboardModifier.ControlModifier:
            if key == Qt.Key.Key_Z:
                self.undo_stack.undo()
                return
            if key == Qt.Key.Key_Y:
                self.undo_stack.redo()
                return
        if key == Qt.Key.Key_Up:
            self.shift_selected_pitch(12 if (mods & Qt.KeyboardModifier.ShiftModifier) else 1)
            return
        if key == Qt.Key.Key_Down:
            self.shift_selected_pitch(-12 if (mods & Qt.KeyboardModifier.ShiftModifier) else -1)
            return
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace, Qt.Key.Key_0):
            self.set_selected_rest()
            return
        super().keyPressEvent(event)

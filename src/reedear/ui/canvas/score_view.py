"""Interactive Digital Jianpu QGraphicsView with multi-page rendering, selection, and playhead."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QSize, Qt, Signal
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
    QGraphicsLineItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
    QWidget,
)

from reedear.models.raw import RawNoteEvent
from reedear.models.score import ScoreDocument, ScoreNote
from reedear.theory import score_editor
from reedear.ui.canvas import scene_helpers, undo_commands
from reedear.ui.canvas.canvas_keys import handle_canvas_key_press
from reedear.ui.canvas.layout_engine import compute_score_layout
from reedear.ui.canvas.layout_types import ScoreLayoutResult
from reedear.ui.canvas.undo_advanced import (
    SelectionState,
    push_view_mutation,
    resolve_active_slot_ids,
)
from reedear.ui.theme import CanvasPalette, theme_manager


class JianpuScoreView(QGraphicsView):
    """HiDPI vector Jianpu canvas supporting per-beat dash/rest selection, undo/redo, & playhead."""

    selection_changed = Signal(list)
    note_audition_requested = Signal(int)
    note_time_clicked = Signal(float)
    header_edit_requested = Signal()
    play_toggle_requested = Signal()
    ab_loop_toggle_requested = Signal()
    score_modified = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent=parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.undo_stack = QUndoStack(self)
        self._doc: ScoreDocument | None = None
        self._layout: ScoreLayoutResult | None = None
        self._selected_ids: set[str] = set()
        self._selected_slot: tuple[str, int] | None = None
        self._page_y_offsets: list[float] = []
        self._zoom = 1.0
        self._drag_origin: QPointF | None = None
        self._loop_bars: tuple[int, int] | None = None
        self._loop_rects: list[QGraphicsRectItem] = []
        self._playhead = QGraphicsLineItem()
        self._playhead.setZValue(50.0)
        self._playhead.setVisible(False)
        self._scene.addItem(self._playhead)

        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled, False)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        theme_manager.theme_changed.connect(self._on_theme_changed)
        self._apply_surface_bg(theme_manager.palette)

    def _apply_surface_bg(self, palette: CanvasPalette) -> None:
        self._scene.setBackgroundBrush(QBrush(QColor(palette.surface_bg)))
        self._playhead.setPen(QPen(QColor(palette.playhead), 2.2))

    def _on_theme_changed(self, palette: CanvasPalette) -> None:
        self._apply_surface_bg(palette)
        self.set_loop_measure_range(self._loop_bars)
        self._scene.update()

    @property
    def document(self) -> ScoreDocument | None:
        return self._doc

    @property
    def selected_note_ids(self) -> set[str]:
        return set(self._selected_ids)

    @property
    def selected_slot(self) -> tuple[str, int] | None:
        return self._selected_slot

    def sizeHint(self) -> QSize:
        return QSize(640, 320)

    def minimumSizeHint(self) -> QSize:
        return QSize(320, 180)

    def set_document(self, doc: ScoreDocument, clear_undo: bool = True) -> None:
        score_editor.normalize_rest_atoms(doc)
        self._doc, self._selected_slot, self._loop_bars = doc, None, None
        self._selected_ids.clear()
        if clear_undo:
            self.undo_stack.clear()
        self.rebuild_layout()
        self.selection_changed.emit([])

    def rebuild_layout(self) -> None:
        self._scene.removeItem(self._playhead)
        self._loop_rects.clear()
        self._scene.clear()
        self._scene.addItem(self._playhead)
        self._playhead.setVisible(False)
        self._page_y_offsets.clear()
        if self._doc is None:
            return
        self._layout = compute_score_layout(self._doc)
        self._page_y_offsets = scene_helpers.populate_score_scene(
            self._scene, self._doc, self._layout, self._selected_ids, lambda: self._selected_slot
        )
        self.set_loop_measure_range(self._loop_bars)
        self._scene.update()

    def set_loop_measure_range(self, bar_range: tuple[int, int] | None) -> None:
        self._loop_bars = bar_range
        scene_helpers.rebuild_ab_loop_overlays(
            self._scene, self._loop_rects, self._loop_bars, self._layout, self._page_y_offsets
        )

    def selected_notes(self) -> list[tuple[int, ScoreNote]]:
        if self._doc is None or not self._selected_ids:
            return []
        return [(m, n) for m, n in self._doc.all_notes() if n.note_id in self._selected_ids]

    def selected_measure_indices(self) -> set[int]:
        return {m_idx for m_idx, _ in self.selected_notes()}

    def select_note_ids(
        self, note_ids: set[str], audition: bool = True,
        ensure_visible: bool = False, slot: tuple[str, int] | None = None,
    ) -> None:
        self._selected_ids.clear()
        self._selected_ids.update(note_ids)
        self._selected_slot = slot if (slot and slot[0] in self._selected_ids) else None
        self._scene.update()
        self.viewport().update()
        sel = self.selected_notes()
        self.selection_changed.emit(sel)
        if len(sel) == 1 and self._doc is not None:
            m_idx, note = sel[0]
            slot_off = (self._selected_slot[1] * 12) if self._selected_slot else 0
            if audition and note.midi_pitch is not None:
                self.note_audition_requested.emit(int(note.midi_pitch))
            self.note_time_clicked.emit(self._doc.tick_to_seconds(m_idx, note.start_tick + slot_off))
            if ensure_visible and self._layout and note.note_id in self._layout.glyph_by_note_id:
                p_idx, g = self._layout.glyph_by_note_id[note.note_id]
                py = self._page_y_offsets[p_idx]
                self.ensureVisible(24.0 + g.x_center - 30.0, py + g.y_baseline - 40.0, 60.0, 80.0)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        pt = self.mapToScene(event.position().toPoint())
        if self._page_y_offsets and 24.0 <= pt.y() <= self._page_y_offsets[0] + 148.0:
            self.header_edit_requested.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_origin = self.mapToScene(event.position().toPoint())
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        super().mouseReleaseEvent(event)
        if event.button() != Qt.MouseButton.LeftButton or self._drag_origin is None:
            return
        end_pt = self.mapToScene(event.position().toPoint())
        ctrl = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        new_ids, slot = scene_helpers.select_from_release_drag(
            self._layout, self._page_y_offsets, self._drag_origin, end_pt, ctrl, self._selected_ids
        )
        self._drag_origin = None
        self.select_note_ids(new_ids, audition=True, slot=slot)

    def _on_edit_applied(self) -> None:
        self.rebuild_layout()
        sel = self.selected_notes()
        self.selection_changed.emit(sel)
        if len(sel) == 1 and sel[0][1].midi_pitch is not None:
            self.note_audition_requested.emit(int(sel[0][1].midi_pitch))
        self.score_modified.emit()

    def _restore_sel(self, state: SelectionState) -> None:
        self._selected_ids.clear()
        self._selected_ids.update(state[0])
        self._selected_slot = state[1]

    def shift_selected_pitch(self, delta_semitones: int) -> None:
        if not (self._doc and self._selected_ids):
            return
        if self._selected_slot and self._selected_slot[1] > 0:
            push_view_mutation(
                self, f"Shift {delta_semitones:+d}",
                lambda d: score_editor.shift_notes_pitch(d, resolve_active_slot_ids(self, d), delta_semitones),
            )
            return
        self.undo_stack.push(
            undo_commands.ShiftNotesPitchCommand(self._doc, self._selected_ids, delta_semitones, self._on_edit_applied)
        )

    def set_selected_degree(self, degree: int) -> None:
        if self._selected_ids:
            push_view_mutation(self, f"Degree {degree}", lambda d: score_editor.set_notes_degree(d, resolve_active_slot_ids(self, d), degree))

    def set_selected_rest(self) -> None:
        if self._selected_ids:
            push_view_mutation(self, "Set Rest", lambda d: score_editor.set_notes_to_rest(d, resolve_active_slot_ids(self, d)))

    def split_selected_note(self) -> None:
        sel = self.selected_notes()
        if len(sel) != 1 or sel[0][1].duration_ticks < 4:
            return
        if self._selected_slot and self._selected_slot[1] > 0:
            push_view_mutation(self, "Detach Beat", lambda d: resolve_active_slot_ids(self, d))
            return
        push_view_mutation(self, "Split Note", lambda d: score_editor.split_note_in_half(d, sel[0][1].note_id))

    def merge_selected_note(self) -> None:
        if sel := self.selected_notes():
            push_view_mutation(self, "Merge Note", lambda d: score_editor.merge_with_next_note(d, sel[0][1].note_id))

    def toggle_selected_tie(self) -> None:
        sel = self.selected_notes()
        if len(sel) == 1 and not sel[0][1].is_rest:
            push_view_mutation(self, "Toggle Tie", lambda d: score_editor.toggle_tie_to_next(d, sel[0][1].note_id))

    def update_selected_lyric(self, lyric: str) -> None:
        sel = self.selected_notes()
        if self._doc and len(sel) == 1:
            self.undo_stack.push(
                undo_commands.EditNoteLyricCommand(self._doc, sel[0][1].note_id, lyric, self._on_edit_applied)
            )

    def apply_bulk_lyrics(self, text_or_lrc: str) -> int:
        if self._doc is None or not text_or_lrc.strip():
            return 0
        start_id = sel[0][1].note_id if len(sel := self.selected_notes()) == 1 else None
        box = [0]
        push_view_mutation(self, "Bulk Lyrics", lambda d: box.__setitem__(0, score_editor.fill_bulk_lyrics(d, text_or_lrc, start_id)))
        return box[0]

    def update_header_meta(self, title: str, credit: str) -> None:
        push_view_mutation(
            self, "Edit Header",
            lambda d: setattr(d, "title", title.strip() or d.title) or setattr(d, "credit", credit.strip()),
        )

    def switch_selected_measures_stem(self, stem_notes: list[RawNoteEvent]) -> None:
        m_idxs = self.selected_measure_indices()
        if self._doc and m_idxs and stem_notes:
            self.undo_stack.push(
                undo_commands.SwitchMeasuresStemCommand(self._doc, m_idxs, stem_notes, self._on_edit_applied)
            )

    def set_playhead_time(self, time_sec: float, visible: bool = True) -> None:
        scene_helpers.update_playhead_line(
            self, self._playhead, self._doc, self._layout, self._page_y_offsets, time_sec, visible
        )

    def zoom_by(self, factor: float) -> None:
        new_z = max(0.55, min(2.4, self._zoom * factor))
        self.scale(new_z / self._zoom, new_z / self._zoom)
        self._zoom = new_z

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
        if handle_canvas_key_press(self, event):
            event.accept()
            return
        super().keyPressEvent(event)

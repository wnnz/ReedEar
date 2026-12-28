"""QGraphicsScene page item, slot-aware hit-testing, and AB-loop overlays for JianpuScoreView."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsLineItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
    QStyleOptionGraphicsItem,
    QWidget,
)

from reedear.models.score import ScoreDocument
from reedear.ui.canvas.layout_types import PageBox, ScoreLayoutResult
from reedear.ui.canvas.painter import paint_score_page
from reedear.ui.theme import theme_manager


class ScorePageGraphicsItem(QGraphicsItem):
    """Single vector score page rendered inside QGraphicsScene."""

    def __init__(
        self,
        doc: ScoreDocument,
        page: PageBox,
        total: int,
        selected: set[str],
        slot_getter: Callable[[], tuple[str, int] | None] | None = None,
    ) -> None:
        super().__init__()
        self._doc = doc
        self._page = page
        self._total = total
        self._selected = selected
        self._slot_getter = slot_getter

    def boundingRect(self) -> QRectF:
        return QRectF(0.0, 0.0, self._page.width, self._page.height)

    def paint(
        self, painter: QPainter, _opt: QStyleOptionGraphicsItem, _w: QWidget | None = None
    ) -> None:
        pal = theme_manager.palette
        sel_slot = self._slot_getter() if self._slot_getter is not None else None
        paint_score_page(
            painter, self._doc, self._page, pal, self._selected, True, self._total, sel_slot
        )
        painter.setPen(QPen(QColor(pal.border), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(0.5, 0.5, self._page.width - 1.0, self._page.height - 1.0))


def populate_score_scene(
    scene: QGraphicsScene,
    doc: ScoreDocument,
    layout: ScoreLayoutResult,
    selected_ids: set[str],
    slot_getter: Callable[[], tuple[str, int] | None],
    page_gap: float = 32.0,
) -> list[float]:
    """Mount ScorePageGraphicsItems onto `scene` and return per-page Y scene offsets."""
    y_offsets: list[float] = []
    y_off, total_p, max_w = 24.0, len(layout.pages), 960.0
    for page in layout.pages:
        y_offsets.append(y_off)
        item = ScorePageGraphicsItem(doc, page, total_p, selected_ids, slot_getter)
        item.setPos(24.0, y_off)
        scene.addItem(item)
        y_off += page.height + page_gap
        max_w = max(max_w, page.width + 48.0)
    scene.setSceneRect(0.0, 0.0, max_w, y_off)
    return y_offsets


def hit_test_layout_slot(
    layout: ScoreLayoutResult | None,
    page_y_offsets: list[float],
    scene_x: float,
    scene_y: float,
) -> tuple[str, int] | None:
    """Return (note_id, slot_index) for direct glyph hit OR nearest beat slot in clicked measure."""
    if layout is None:
        return None
    best_direct: tuple[str, int] | None = None
    best_direct_dist = 1e12

    for p_idx, page in enumerate(layout.pages):
        py = page_y_offsets[p_idx]
        for row in page.rows:
            for g in row.glyphs:
                hx, hy, hw, hh = g.hit_rect
                box = QRectF(24.0 + hx - 5.0, py + hy - 5.0, hw + 10.0, hh + 10.0)
                if box.contains(scene_x, scene_y):
                    dx = scene_x - (24.0 + g.x_center)
                    dy = scene_y - (py + g.y_baseline - 4.0)
                    dist = dx * dx + dy * dy
                    if dist < best_direct_dist:
                        best_direct_dist = dist
                        best_direct = (g.note_id, g.slot_index)
    if best_direct is not None:
        return best_direct

    # Fallback: clicking blank space inside a measure selects the nearest glyph/dash slot in that bar
    for p_idx, page in enumerate(layout.pages):
        py = page_y_offsets[p_idx]
        for row in page.rows:
            for mb in row.measures:
                m_box = QRectF(
                    24.0 + mb.x_left,
                    py + mb.y_top - 14.0,
                    mb.x_right - mb.x_left,
                    (mb.y_bottom - mb.y_top) + 28.0,
                )
                if m_box.contains(scene_x, scene_y):
                    bar_glyphs = [g for g in row.glyphs if g.measure_idx == mb.measure_idx]
                    if bar_glyphs:
                        nearest = min(bar_glyphs, key=lambda g: abs(scene_x - (24.0 + g.x_center)))
                        return (nearest.note_id, nearest.slot_index)
    return None


def hit_test_layout_point(
    layout: ScoreLayoutResult | None,
    page_y_offsets: list[float],
    scene_x: float,
    scene_y: float,
) -> set[str]:
    """Return single-element note_id set for point click."""
    slot = hit_test_layout_slot(layout, page_y_offsets, scene_x, scene_y)
    return {slot[0]} if slot is not None else set()


def hit_test_layout_rect(
    layout: ScoreLayoutResult | None,
    page_y_offsets: list[float],
    rect: QRectF,
) -> set[str]:
    """Return all note_ids intersecting scene-coordinate rubber-band `rect`."""
    if layout is None:
        return set()
    found: set[str] = set()
    for p_idx, page in enumerate(layout.pages):
        py = page_y_offsets[p_idx]
        for row in page.rows:
            for g in row.glyphs:
                hx, hy, hw, hh = g.hit_rect
                if rect.intersects(QRectF(24.0 + hx, py + hy, hw, hh)):
                    found.add(g.note_id)
    return found


def select_from_release_drag(
    layout: ScoreLayoutResult | None,
    page_y_offsets: list[float],
    origin_pt: object,
    end_pt: object,
    ctrl_held: bool,
    current_ids: set[str],
) -> tuple[set[str], tuple[str, int] | None]:
    """Compute (new_selected_ids, new_slot) for point click or rubber-band drag release."""
    from PySide6.QtCore import QPointF

    p0 = origin_pt if isinstance(origin_pt, QPointF) else QPointF()
    p1 = end_pt if isinstance(end_pt, QPointF) else QPointF()
    if (p1 - p0).manhattanLength() < 10.0:
        slot = hit_test_layout_slot(layout, page_y_offsets, p1.x(), p1.y())
        hits = {slot[0]} if slot is not None else set()
        new_ids = (current_ids ^ hits) if ctrl_held else hits
        return new_ids, (None if ctrl_held else slot)
    box = QRectF(p0, p1).normalized()
    return hit_test_layout_rect(layout, page_y_offsets, box), None


def rebuild_ab_loop_overlays(
    scene: QGraphicsScene,
    existing_rects: list[QGraphicsRectItem],
    loop_bars: tuple[int, int] | None,
    layout: ScoreLayoutResult | None,
    page_y_offsets: list[float],
) -> None:
    """Clear and recreate translucent dashed AB-loop measure highlights on `scene`."""
    for item in existing_rects:
        scene.removeItem(item)
    existing_rects.clear()
    if loop_bars is None or layout is None:
        return
    pal = theme_manager.palette
    fill = QColor(pal.accent)
    fill.setAlpha(28 if pal.name == "light" else 48)
    pen = QPen(QColor(pal.accent), 1.2, Qt.PenStyle.DashLine)
    b0, b1 = loop_bars
    for m_idx in range(b0, b1 + 1):
        entry = layout.measure_lookup.get(m_idx)
        if entry is None:
            continue
        p_idx, mb = entry
        py = page_y_offsets[p_idx]
        rect_item = scene.addRect(
            QRectF(
                24.0 + mb.x_left,
                py + mb.y_top - 1.0,
                mb.x_right - mb.x_left,
                mb.y_bottom - mb.y_top + 6.0,
            ),
            pen,
            QBrush(fill),
        )
        rect_item.setZValue(15.0)
        existing_rects.append(rect_item)


def update_playhead_line(
    view: QGraphicsView,
    playhead: QGraphicsLineItem,
    doc: ScoreDocument | None,
    layout: ScoreLayoutResult | None,
    page_y_offsets: list[float],
    time_sec: float,
    visible: bool,
) -> None:
    """Position vertical 60Hz playhead inside `view` and keep it scrolled into view."""
    if not visible or doc is None or layout is None:
        playhead.setVisible(False)
        return
    m_idx, tick_in_m = doc.seconds_to_position(time_sec)
    if (entry := layout.measure_lookup.get(m_idx)) is None:
        playhead.setVisible(False)
        return
    p_idx, mbox = entry
    py = page_y_offsets[p_idx]
    ratio = min(1.0, max(0.0, tick_in_m / max(1, doc.bar_ticks)))
    x_pos = 24.0 + mbox.x_left + 12.0 + ratio * max(10.0, (mbox.x_right - mbox.x_left - 24.0))
    playhead.setLine(x_pos, py + mbox.y_top - 4.0, x_pos, py + mbox.y_bottom + 4.0)
    playhead.setVisible(True)
    view.ensureVisible(QRectF(x_pos - 20.0, py + mbox.y_top - 30.0, 40.0, 120.0), 40, 60)

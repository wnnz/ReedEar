"""QGraphicsScene page item, hit-testing, and AB-loop measure overlay helpers for JianpuScoreView."""

from __future__ import annotations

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

    def __init__(self, doc: ScoreDocument, page: PageBox, total: int, selected: set[str]) -> None:
        super().__init__()
        self._doc, self._page, self._total, self._selected = doc, page, total, selected

    def boundingRect(self) -> QRectF:
        return QRectF(0.0, 0.0, self._page.width, self._page.height)

    def paint(
        self, painter: QPainter, _opt: QStyleOptionGraphicsItem, _w: QWidget | None = None
    ) -> None:
        pal = theme_manager.palette
        paint_score_page(painter, self._doc, self._page, pal, self._selected, True, self._total)
        painter.setPen(QPen(QColor(pal.border), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(0.5, 0.5, self._page.width - 1.0, self._page.height - 1.0))


def hit_test_layout_rect(
    layout: ScoreLayoutResult | None,
    page_y_offsets: list[float],
    rect: QRectF,
) -> set[str]:
    """Return all primary note_ids intersecting scene-coordinate `rect`."""
    if layout is None:
        return set()
    found: set[str] = set()
    for p_idx, page in enumerate(layout.pages):
        py = page_y_offsets[p_idx]
        for row in page.rows:
            for g in row.glyphs:
                if not g.is_sustain_dash:
                    hx, hy, hw, hh = g.hit_rect
                    if rect.intersects(QRectF(24.0 + hx, py + hy, hw, hh)):
                        found.add(g.note_id)
    return found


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

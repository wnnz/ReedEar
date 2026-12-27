"""Engraving helpers for barlines, final double barline, measure numbers, triplets, and slide marks."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen

from reedear.i18n import tr
from reedear.models.score import ScoreDocument
from reedear.ui.canvas.layout_types import GlyphLayout, RowBox, TripletBracket
from reedear.ui.theme.tokens import CanvasPalette

_CJK_FONTS = "Noto Sans CJK SC, Microsoft YaHei UI, PingFang SC, SimHei, sans-serif"


def make_score_font(size_pt: float, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    font = QFont(_CJK_FONTS)
    font.setPointSizeF(size_pt)
    font.setWeight(weight)
    return font


def draw_row_barlines_and_badges(
    painter: QPainter,
    row: RowBox,
    palette: CanvasPalette,
) -> None:
    """Draw row measure number, modulation badges, grid barlines, and final double barline."""
    if not row.measures:
        return
    b_top = row.y_baseline - 17.5
    b_bot = row.y_baseline + 7.5
    bar_color = QColor(palette.barline_ink)
    thin_pen = QPen(bar_color, 1.45)

    # Subtle row-leading measure number above the first barline
    first_mb = row.measures[0]
    painter.setPen(QColor(palette.secondary_ink))
    painter.setFont(make_score_font(8.2, QFont.Weight.Medium))
    painter.drawText(
        QRectF(first_mb.x_left - 4.0, b_top - 15.0, 28.0, 12.0),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        str(first_mb.measure_number),
    )

    painter.setPen(thin_pen)
    painter.drawLine(QPointF(first_mb.x_left, b_top), QPointF(first_mb.x_left, b_bot))

    for mbox in row.measures:
        if mbox.is_final_bar:
            # Classic publication thin + thick final double barline '||'
            painter.setPen(thin_pen)
            painter.drawLine(
                QPointF(mbox.x_right - 4.5, b_top),
                QPointF(mbox.x_right - 4.5, b_bot),
            )
            thick_pen = QPen(bar_color, 3.1)
            thick_pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            painter.setPen(thick_pen)
            painter.drawLine(QPointF(mbox.x_right, b_top + 0.8), QPointF(mbox.x_right, b_bot - 0.8))
            painter.setPen(thin_pen)
        else:
            painter.setPen(thin_pen)
            painter.drawLine(QPointF(mbox.x_right, b_top), QPointF(mbox.x_right, b_bot))

        if mbox.key_change:
            x_lbl = mbox.x_left + (18.0 if mbox is first_mb else 3.0)
            painter.setPen(QColor(palette.accent))
            painter.setFont(make_score_font(8.8, QFont.Weight.Bold))
            painter.drawText(
                QRectF(x_lbl, b_top - 22.5, 84.0, 14.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                tr("score.key_change", key=mbox.key_change),
            )
            painter.setPen(thin_pen)


def draw_triplet_brackets(
    painter: QPainter,
    triplets: list[TripletBracket],
    color: QColor,
) -> None:
    """Draw top bracket with centered '3' over triplet beat groups."""
    if not triplets:
        return
    pen = QPen(color, 1.15)
    painter.setFont(make_score_font(8.2, QFont.Weight.Bold))
    for tb in triplets:
        mid = 0.5 * (tb.x1 + tb.x2)
        y = tb.y_top
        painter.setPen(pen)
        painter.drawLine(QPointF(tb.x1, y + 4.0), QPointF(tb.x1, y))
        painter.drawLine(QPointF(tb.x1, y), QPointF(mid - 6.5, y))
        painter.drawLine(QPointF(mid + 6.5, y), QPointF(tb.x2, y))
        painter.drawLine(QPointF(tb.x2, y), QPointF(tb.x2, y + 4.0))
        painter.drawText(
            QRectF(mid - 7.0, y - 6.5, 14.0, 13.0),
            Qt.AlignmentFlag.AlignCenter,
            "3",
        )


def draw_chromatic_slide_mark(
    painter: QPainter,
    g: GlyphLayout,
    doc: ScoreDocument,
    palette: CanvasPalette,
) -> None:
    """Draw optional chromatic slide push indicator ('▸') for C-chromatic harmonica black keys."""
    if (
        not doc.show_chromatic_slide
        or not doc.harmonica_preset.startswith("chromatic")
        or not g.requires_slide
        or g.is_sustain_dash
    ):
        return
    painter.setPen(QColor(palette.accent))
    painter.setFont(make_score_font(7.8, QFont.Weight.Bold))
    painter.drawText(
        QRectF(g.x_center + 5.5, g.y_baseline - 22.0, 12.0, 12.0),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        "▸",
    )

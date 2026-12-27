"""Shared QPainter renderer for Pure Digital Jianpu pages (screen & PDF/SVG/PNG)."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen

from reedear.i18n import tr
from reedear.models.score import ScoreDocument
from reedear.ui.canvas.layout_engine import MARGIN_X
from reedear.ui.canvas.layout_types import GlyphLayout, PageBox, RowBox, TieBracket
from reedear.ui.theme.tokens import CanvasPalette

_CJK_FONTS = "Noto Sans CJK SC, Microsoft YaHei UI, PingFang SC, SimHei, sans-serif"


def _make_font(size_pt: float, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    font = QFont(_CJK_FONTS)
    font.setPointSizeF(size_pt)
    font.setWeight(weight)
    return font


def _draw_page_header(
    painter: QPainter,
    doc: ScoreDocument,
    page: PageBox,
    palette: CanvasPalette,
) -> None:
    w = page.width
    painter.setPen(QColor(palette.primary_ink))
    painter.setFont(_make_font(20.0, QFont.Weight.DemiBold))
    painter.drawText(
        QRectF(MARGIN_X, 42.0, w - 2 * MARGIN_X, 34.0),
        Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
        doc.title or tr("score.untitled"),
    )

    painter.setPen(QColor(palette.secondary_ink))
    painter.setFont(_make_font(11.0, QFont.Weight.Normal))
    painter.drawText(
        QRectF(MARGIN_X, 78.0, w - 2 * MARGIN_X, 22.0),
        Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
        tr("score.selected_key", key=doc.display_key),
    )

    # Top-left: 1=X  stacked time-signature  ♩=BPM
    meta_y = 114.0
    painter.setPen(QColor(palette.primary_ink))
    painter.setFont(_make_font(12.0, QFont.Weight.Medium))
    key_txt = f"1={doc.display_key}"
    painter.drawText(QRectF(MARGIN_X, meta_y, 56.0, 26.0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, key_txt)

    ts_x = MARGIN_X + 46.0
    painter.setFont(_make_font(9.5, QFont.Weight.Bold))
    painter.drawText(QRectF(ts_x, meta_y - 2.0, 18.0, 14.0), Qt.AlignmentFlag.AlignCenter, str(doc.beats_per_bar))
    painter.drawLine(QPointF(ts_x + 3.0, meta_y + 13.0), QPointF(ts_x + 15.0, meta_y + 13.0))
    painter.drawText(QRectF(ts_x, meta_y + 13.0, 18.0, 14.0), Qt.AlignmentFlag.AlignCenter, str(doc.beat_unit))

    painter.setFont(_make_font(11.5, QFont.Weight.Medium))
    bpm_int = round(doc.bpm)
    painter.drawText(
        QRectF(ts_x + 26.0, meta_y, 90.0, 26.0),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        f"♩={bpm_int}",
    )

    # Top-right credit
    painter.setPen(QColor(palette.secondary_ink))
    painter.setFont(_make_font(9.5, QFont.Weight.Normal))
    credit = doc.credit or tr("score.credit")
    painter.drawText(
        QRectF(w - MARGIN_X - 240.0, meta_y, 240.0, 26.0),
        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        credit,
    )


def _draw_flat_top_tie(painter: QPainter, tie: TieBracket, color: QColor) -> None:
    """Draw smooth flat-top rounded tie bracket matching modern Chinese digital Jianpu."""
    span = max(8.0, tie.x2 - tie.x1)
    r = min(7.0, span * 0.25)
    path = QPainterPath()
    path.moveTo(tie.x1, tie.y_base)
    path.quadTo(tie.x1 + 1.0, tie.y_top, tie.x1 + r, tie.y_top)
    path.lineTo(tie.x2 - r, tie.y_top)
    path.quadTo(tie.x2 - 1.0, tie.y_top, tie.x2, tie.y_base)
    pen = QPen(color, 1.35)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(path)


def _draw_glyph_dots_and_lyric(
    painter: QPainter,
    g: GlyphLayout,
    ink: QColor,
    palette: CanvasPalette,
) -> None:
    if g.octave_shift != 0:
        painter.setBrush(ink)
        painter.setPen(Qt.PenStyle.NoPen)
        cnt = min(3, abs(g.octave_shift))
        if g.octave_shift > 0:
            for i in range(cnt):
                painter.drawEllipse(QPointF(g.x_center, g.y_baseline - 21.5 - i * 4.6), 1.85, 1.85)
        else:
            for i in range(cnt):
                painter.drawEllipse(QPointF(g.x_center, g.beam_bottom_y + 4.8 + i * 4.6), 1.85, 1.85)

    if g.lyric:
        painter.setPen(QColor(palette.lyric_ink))
        painter.setFont(_make_font(10.5, QFont.Weight.Normal))
        lyric_y = max(g.y_baseline + 18.0, g.beam_bottom_y + (12.0 if g.octave_shift < 0 else 4.0))
        painter.drawText(
            QRectF(g.x_center - 18.0, lyric_y, 36.0, 18.0),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
            g.lyric,
        )


def _draw_glyph(
    painter: QPainter,
    g: GlyphLayout,
    palette: CanvasPalette,
    is_selected: bool,
    show_range_warn: bool,
) -> None:
    if is_selected and not g.is_sustain_dash:
        hx, hy, hw, hh = g.hit_rect
        painter.setPen(QPen(QColor(palette.selection_border), 1.2))
        painter.setBrush(QColor(palette.selection_bg))
        painter.drawRoundedRect(QRectF(hx, hy, hw, hh), 5.0, 5.0)

    if g.out_of_range and show_range_warn:
        ink = QColor(palette.out_of_range_ink)
    elif g.is_tied_target:
        ink = QColor(palette.tied_note_ink)
    else:
        ink = QColor(palette.primary_ink)

    painter.setPen(ink)
    painter.setFont(_make_font(15.5, QFont.Weight.Bold))
    painter.drawText(
        QRectF(g.x_center - 12.0, g.y_baseline - 19.0, 24.0, 24.0),
        Qt.AlignmentFlag.AlignCenter,
        g.text,
    )
    if g.accidental:
        painter.setFont(_make_font(9.5, QFont.Weight.Bold))
        painter.drawText(
            QRectF(g.x_center - 17.5, g.y_baseline - 20.0, 12.0, 14.0),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            g.accidental,
        )
    if g.has_aug_dot:
        painter.setBrush(ink)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(g.x_center + 9.2, g.y_baseline - 6.5), 1.8, 1.8)
    _draw_glyph_dots_and_lyric(painter, g, ink, palette)


def _draw_row(
    painter: QPainter,
    row: RowBox,
    palette: CanvasPalette,
    selected_ids: set[str],
    show_range_warn: bool,
) -> None:
    if not row.measures:
        return
    # Barlines '|' aligned vertically across 4 columns
    bar_pen = QPen(QColor(palette.barline_ink), 1.45)
    painter.setPen(bar_pen)
    b_top = row.y_baseline - 17.5
    b_bot = row.y_baseline + 7.5
    painter.drawLine(QPointF(row.measures[0].x_left, b_top), QPointF(row.measures[0].x_left, b_bot))
    for mbox in row.measures:
        painter.drawLine(QPointF(mbox.x_right, b_top), QPointF(mbox.x_right, b_bot))
        if mbox.key_change:
            painter.setPen(QColor(palette.accent))
            painter.setFont(_make_font(9.0, QFont.Weight.DemiBold))
            painter.drawText(
                QRectF(mbox.x_left + 2.0, b_top - 16.0, 64.0, 14.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                f"1={mbox.key_change}",
            )
            painter.setPen(bar_pen)

    # Underline beams
    beam_pen = QPen(QColor(palette.primary_ink), 1.55)
    painter.setPen(beam_pen)
    for bm in row.beams:
        painter.drawLine(QPointF(bm.x1, bm.y), QPointF(bm.x2, bm.y))

    # Ties
    tie_color = QColor(palette.slur_ink)
    for tie in row.ties:
        _draw_flat_top_tie(painter, tie, tie_color)

    # Glyphs, dots, and optional lyrics
    for g in row.glyphs:
        _draw_glyph(painter, g, palette, g.note_id in selected_ids, show_range_warn)


def paint_score_page(
    painter: QPainter,
    doc: ScoreDocument,
    page: PageBox,
    palette: CanvasPalette,
    selected_ids: set[str] | None = None,
    show_range_warn: bool = True,
    total_pages: int = 1,
) -> None:
    """Paint one full PageBox onto any QPainter target."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    painter.fillRect(QRectF(0.0, 0.0, page.width, page.height), QColor(palette.paper_bg))

    if page.has_header:
        _draw_page_header(painter, doc, page, palette)

    sel = selected_ids or set()
    for row in page.rows:
        _draw_row(painter, row, palette, sel, show_range_warn)

    if total_pages > 1:
        painter.setPen(QColor(palette.secondary_ink))
        painter.setFont(_make_font(9.0))
        painter.drawText(
            QRectF(0.0, page.height - 42.0, page.width, 20.0),
            Qt.AlignmentFlag.AlignCenter,
            f"{page.page_index + 1} / {total_pages}",
        )
    painter.restore()

"""Publication-grade Digital Jianpu exporters (A4 Vector PDF, Vector SVG, 300-DPI PNG)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QMarginsF, QRect, QSize
from PySide6.QtGui import QColor, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter
from PySide6.QtSvg import QSvgGenerator

from reedear.models.score import ScoreDocument
from reedear.theory.musicxml_exporter import write_score_musicxml
from reedear.ui.canvas.layout_engine import PAGE_HEIGHT, PAGE_WIDTH, compute_score_layout
from reedear.ui.canvas.painter import paint_score_page
from reedear.ui.theme.tokens import PRINT_PALETTE


def export_score_musicxml(doc: ScoreDocument, out_path: str | Path) -> Path:
    """Export ScoreDocument to MusicXML 4.0 (.musicxml) for MuseScore / Finale / Dorico."""
    return write_score_musicxml(doc, out_path)


def export_score_pdf(doc: ScoreDocument, out_path: str | Path) -> Path:
    """Export ScoreDocument to a multi-page A4 vector PDF using crisp white PRINT_PALETTE."""
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    layout = compute_score_layout(doc)

    writer = QPdfWriter(str(target))
    writer.setResolution(300)
    page_layout = QPageLayout(
        QPageSize(QPageSize.PageSizeId.A4),
        QPageLayout.Orientation.Portrait,
        QMarginsF(0.0, 0.0, 0.0, 0.0),
    )
    writer.setPageLayout(page_layout)

    painter = QPainter(writer)
    try:
        vp = painter.viewport()
        scale = min(vp.width() / PAGE_WIDTH, vp.height() / PAGE_HEIGHT)
        total_p = len(layout.pages)
        for idx, page in enumerate(layout.pages):
            if idx > 0:
                writer.newPage()
            painter.save()
            painter.scale(scale, scale)
            paint_score_page(
                painter,
                doc,
                page,
                PRINT_PALETTE,
                selected_ids=set(),
                show_range_warn=False,
                total_pages=total_p,
            )
            painter.restore()
    finally:
        painter.end()
    return target


def export_score_svg(doc: ScoreDocument, out_path: str | Path) -> Path:
    """Export ScoreDocument (all pages stacked vertically) to a lossless vector SVG."""
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    layout = compute_score_layout(doc)
    total_p = len(layout.pages)
    total_h = int(total_p * PAGE_HEIGHT)
    w_int = int(PAGE_WIDTH)

    gen = QSvgGenerator()
    gen.setFileName(str(target))
    gen.setSize(QSize(w_int, total_h))
    gen.setViewBox(QRect(0, 0, w_int, total_h))
    gen.setTitle(doc.title)

    painter = QPainter(gen)
    try:
        for idx, page in enumerate(layout.pages):
            painter.save()
            painter.translate(0.0, idx * PAGE_HEIGHT)
            paint_score_page(
                painter,
                doc,
                page,
                PRINT_PALETTE,
                selected_ids=set(),
                show_range_warn=False,
                total_pages=total_p,
            )
            painter.restore()
    finally:
        painter.end()
    return target


def export_score_png(doc: ScoreDocument, out_path: str | Path, scale: float = 2.0) -> Path:
    """Export ScoreDocument (all pages stacked) to a high-DPI anti-aliased PNG image."""
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    layout = compute_score_layout(doc)
    total_p = len(layout.pages)
    img_w = int(PAGE_WIDTH * scale)
    img_h = int(total_p * PAGE_HEIGHT * scale)

    image = QImage(img_w, img_h, QImage.Format.Format_ARGB32)
    image.fill(QColor(PRINT_PALETTE.paper_bg))

    painter = QPainter(image)
    try:
        painter.scale(scale, scale)
        for idx, page in enumerate(layout.pages):
            painter.save()
            painter.translate(0.0, idx * PAGE_HEIGHT)
            paint_score_page(
                painter,
                doc,
                page,
                PRINT_PALETTE,
                selected_ids=set(),
                show_range_warn=False,
                total_pages=total_p,
            )
            painter.restore()
    finally:
        painter.end()
    image.save(str(target), "PNG")
    return target

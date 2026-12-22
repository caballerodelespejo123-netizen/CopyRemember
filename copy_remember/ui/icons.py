"""Programmatic HiDPI application & tray icons drawn with QPainter."""

from __future__ import annotations

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)


def render_app_pixmap(size: int = 64, *, paused: bool = False) -> QPixmap:
    """Render a crisp clipboard-with-memory-lines app icon at the given pixel size."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)

    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.SmoothPixmapTransform, True)

    s = float(size)
    # Rounded square gradient background
    bg_rect = QRectF(s * 0.06, s * 0.06, s * 0.88, s * 0.88)
    grad = QLinearGradient(bg_rect.topLeft(), bg_rect.bottomRight())
    if paused:
        grad.setColorAt(0.0, QColor("#64748B"))
        grad.setColorAt(1.0, QColor("#475569"))
    else:
        grad.setColorAt(0.0, QColor("#3B82F6"))
        grad.setColorAt(1.0, QColor("#1D4ED8"))

    p.setPen(Qt.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(bg_rect, s * 0.22, s * 0.22)

    # Clipboard board (white card)
    board = QRectF(s * 0.22, s * 0.24, s * 0.56, s * 0.58)
    p.setBrush(QColor("#FFFFFF"))
    p.drawRoundedRect(board, s * 0.08, s * 0.08)

    # Top clip clasp
    clasp = QRectF(s * 0.36, s * 0.16, s * 0.28, s * 0.14)
    p.setBrush(QColor("#DBEAFE") if not paused else QColor("#E2E8F0"))
    p.drawRoundedRect(clasp, s * 0.05, s * 0.05)

    # Inner lines symbolizing saved clipboard history
    line_pen = QPen(QColor("#2563EB") if not paused else QColor("#64748B"))
    line_pen.setWidthF(max(1.5, s * 0.055))
    line_pen.setCapStyle(Qt.RoundCap)
    p.setPen(line_pen)

    p.drawLine(QPointF(s * 0.33, s * 0.44), QPointF(s * 0.67, s * 0.44))
    p.drawLine(QPointF(s * 0.33, s * 0.57), QPointF(s * 0.62, s * 0.57))
    p.drawLine(QPointF(s * 0.33, s * 0.70), QPointF(s * 0.52, s * 0.70))

    # Status indicator badge in bottom-right corner when paused
    if paused:
        dot_r = s * 0.16
        dot_rect = QRectF(s * 0.66, s * 0.66, dot_r * 1.8, dot_r * 1.8)
        p.setPen(QPen(QColor("#FFFFFF"), max(1.0, s * 0.04)))
        p.setBrush(QColor("#F59E0B"))
        p.drawEllipse(dot_rect)
    else:
        # Subtle check accent
        accent_pen = QPen(QColor("#10B981"))
        accent_pen.setWidthF(max(1.5, s * 0.06))
        accent_pen.setCapStyle(Qt.RoundCap)
        accent_pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(accent_pen)
        p.setBrush(Qt.NoBrush)
        path = QPainterPath()
        path.moveTo(s * 0.58, s * 0.69)
        path.lineTo(s * 0.64, s * 0.75)
        path.lineTo(s * 0.74, s * 0.62)
        p.drawPath(path)

    p.end()
    return pm


def build_app_icon(*, paused: bool = False) -> QIcon:
    icon = QIcon()
    for px in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(render_app_pixmap(px, paused=paused))
    return icon

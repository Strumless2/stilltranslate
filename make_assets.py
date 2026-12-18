"""StillTranslate 图标：用 Qt 矢量绘制，输出 icon.png / icon.ico。
运行：.venv\\Scripts\\python.exe make_icon_v2.py
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication
from PIL import Image

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
ASSETS.mkdir(exist_ok=True)


def corner_paths(inset: float, arm: float, radius: float) -> list[QPainterPath]:
    left, top, right, bottom = inset, inset, 1024 - inset, 1024 - inset
    paths: list[QPainterPath] = []
    # top-left
    p = QPainterPath()
    p.moveTo(left + arm, top)
    p.lineTo(left + radius, top)
    p.quadTo(left, top, left, top + radius)
    p.lineTo(left, top + arm)
    paths.append(p)
    # top-right
    p = QPainterPath()
    p.moveTo(right - arm, top)
    p.lineTo(right - radius, top)
    p.quadTo(right, top, right, top + radius)
    p.lineTo(right, top + arm)
    paths.append(p)
    # bottom-left
    p = QPainterPath()
    p.moveTo(left + arm, bottom)
    p.lineTo(left + radius, bottom)
    p.quadTo(left, bottom, left, bottom - radius)
    p.lineTo(left, bottom - arm)
    paths.append(p)
    # bottom-right
    p = QPainterPath()
    p.moveTo(right - arm, bottom)
    p.lineTo(right - radius, bottom)
    p.quadTo(right, bottom, right, bottom - radius)
    p.lineTo(right, bottom - arm)
    paths.append(p)
    return paths


def draw_brackets(p: QPainter, paths: list[QPainterPath], width: float, color: QColor, glow: bool = False):
    pen = QPen(color, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    for path in paths:
        if glow:
            gpen = QPen(QColor(58, 226, 255, 60), width + 34)
            gpen.setCapStyle(Qt.PenCapStyle.RoundCap)
            gpen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(gpen)
        p.drawPath(path)


def draw_snowflake(p: QPainter, cx: float, cy: float, r: float, color: QColor):
    pen = QPen(color, 9.5)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    for i in range(6):
        ang = math.radians(i * 60 - 90)
        ux, uy = math.cos(ang), math.sin(ang)
        tipx, tipy = cx + ux * r, cy + uy * r
        p.drawLine(QPointF(cx + ux * 7, cy + uy * 7), QPointF(tipx, tipy))
        # two little branches at 62% of each arm
        bx, by = cx + ux * r * 0.62, cy + uy * r * 0.62
        for sign in (-1, 1):
            bang = ang + sign * math.radians(52)
            ex, ey = bx + math.cos(bang) * r * 0.30, by + math.sin(bang) * r * 0.30
            p.drawLine(QPointF(bx, by), QPointF(ex, ey))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    p.drawEllipse(QPointF(cx, cy), 7.5, 7.5)


def draw_swap_arrows(p: QPainter, cx: float, cy: float, span: float = 92.0, dy: float = 27.0, color: QColor = QColor("#86EEFF")):
    pen = QPen(color, 17.0)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    half = span / 2.0
    head_w, head_h = 24.0, 19.0
    # top arrow: left -> right
    y1 = cy - dy
    p.drawLine(QPointF(cx - half, y1), QPointF(cx + half, y1))
    p.drawLine(QPointF(cx + half - head_w, y1 - head_h), QPointF(cx + half, y1))
    p.drawLine(QPointF(cx + half - head_w, y1 + head_h), QPointF(cx + half, y1))
    # bottom arrow: right -> left
    y2 = cy + dy
    p.drawLine(QPointF(cx + half, y2), QPointF(cx - half, y2))
    p.drawLine(QPointF(cx - half + head_w, y2 - head_h), QPointF(cx - half, y2))
    p.drawLine(QPointF(cx - half + head_w, y2 + head_h), QPointF(cx - half, y2))


def draw_glyph(p: QPainter, text: str, font: QFont, left: float | None, center_x: float | None, center_y: float):
    path = QPainterPath()
    path.addText(0, 0, font, text)
    bb = path.boundingRect()
    if center_x is not None:
        x = center_x - bb.width() / 2 - bb.left()
    else:
        x = left - bb.left()
    y = center_y - bb.height() / 2 - bb.top()
    p.save()
    p.translate(x, y)
    # subtle shadow for lift (clean, not bevel)
    p.fillPath(path, QColor(3, 18, 48, 70))
    p.translate(0, -6)
    p.fillPath(path, QColor("#FFFFFF"))
    p.restore()
    return bb.width(), bb.height()


def render_icon() -> QImage:
    S = 1024
    img = QImage(S, S, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing | QPainter.RenderHint.SmoothPixmapTransform)

    # ---- rounded square tile
    tile = QPainterPath()
    tile.addRoundedRect(QRectF(20, 20, 984, 984), 214, 214)
    grad = QLinearGradient(QPointF(90, 40), QPointF(930, 980))
    grad.setColorAt(0.0, QColor("#2937A3"))
    grad.setColorAt(0.36, QColor("#17458F"))
    grad.setColorAt(0.70, QColor("#0C6A9C"))
    grad.setColorAt(1.0, QColor("#0A9BC4"))
    p.fillPath(tile, grad)

    # inner glow highlights
    p.save()
    p.setClipPath(tile)
    rg = QRadialGradient(QPointF(310, 170), 670)
    rg.setColorAt(0.0, QColor(125, 165, 255, 88))
    rg.setColorAt(0.55, QColor(125, 165, 255, 22))
    rg.setColorAt(1.0, QColor(125, 165, 255, 0))
    p.fillRect(0, 0, S, S, rg)
    rg2 = QRadialGradient(QPointF(800, 840), 500)
    rg2.setColorAt(0.0, QColor(56, 230, 255, 70))
    rg2.setColorAt(1.0, QColor(56, 230, 255, 0))
    p.fillRect(0, 0, S, S, rg2)
    p.restore()

    # frosty rim
    rim = QPainterPath()
    rim.addRoundedRect(QRectF(24, 24, 976, 976), 210, 210)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(185, 242, 255, 120), 5.0))
    p.drawPath(rim)
    inner = QPainterPath()
    inner.addRoundedRect(QRectF(38, 38, 948, 948), 197, 197)
    p.setPen(QPen(QColor(8, 24, 73, 80), 5.0))
    p.drawPath(inner)

    # ---- freeze-frame brackets
    brackets = corner_paths(inset=148, arm=104, radius=34)
    draw_brackets(p, brackets, 36.0, QColor(66, 222, 255, 56), glow=True)
    draw_brackets(p, brackets, 27.0, QColor("#6DE8FF"))

    # ---- snowflake accent (top-right, inside bracket)
    draw_snowflake(p, 806, 229, 42, QColor("#90F0FF"))

    # ---- typography
    fA = QFont()
    fA.setFamilies(["Segoe UI", "Arial"])
    fA.setPixelSize(372)
    fA.setWeight(QFont.Weight.Bold)
    fW = QFont()
    fW.setFamilies(["Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI"])
    fW.setPixelSize(305)
    fW.setWeight(QFont.Weight.Bold)

    # measure first
    pa = QPainterPath(); pa.addText(0, 0, fA, "A")
    pw = QPainterPath(); pw.addText(0, 0, fW, "文")
    ba, bw = pa.boundingRect(), pw.boundingRect()

    arrow_span = 94.0
    gap = 20.0
    total_w = ba.width() + gap + arrow_span + gap + bw.width()
    start_x = (S - total_w) / 2.0
    cy = 516.0

    draw_glyph(p, "A", fA, left=start_x, center_x=None, center_y=cy)
    arrow_cx = start_x + ba.width() + gap + arrow_span / 2.0
    draw_swap_arrows(p, arrow_cx, cy, span=arrow_span, dy=28.0, color=QColor("#8AEEFF"))
    draw_glyph(p, "文", fW, left=None, center_x=start_x + ba.width() + gap + arrow_span + gap + bw.width() / 2.0, center_y=cy)
    p.end()
    return img


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    img = render_icon()
    out1024 = ASSETS / "icon_1024.png"
    img.save(str(out1024))
    # 512 icon.png
    im = Image.open(out1024).convert("RGBA")
    im512 = im.resize((512, 512), Image.Resampling.LANCZOS)
    im512.save(ASSETS / "icon.png")
    im512.save(ASSETS / "icon.ico", format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("icon written", out1024)


if __name__ == "__main__":
    main()

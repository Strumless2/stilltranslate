"""冻结画面覆盖层与框选覆盖层。"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QWidget

_OVERLAY_FLAGS = (
    Qt.WindowType.FramelessWindowHint
    | Qt.WindowType.WindowStaysOnTopHint
    | Qt.WindowType.Tool
    | Qt.WindowType.NoDropShadowWindowHint
)


def _ui_font(px: int, weight=QFont.Weight.Medium) -> QFont:
    f = QFont()
    f.setFamilies(["Microsoft YaHei UI", "Segoe UI", "Microsoft YaHei"])
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


def _draw_capsule(
    painter: QPainter,
    widget_w: float,
    top: float,
    text: str,
    kind: str = "info",
    spinner_angle: int = 0,
    opacity: float = 1.0,
    height: float = 46.0,
) -> None:
    """顶部居中的深色胶囊提示。kind: loading / done / error / empty / info / select / hint"""
    font = _ui_font(14, QFont.Weight.Medium)
    fm = QFontMetricsF(font)
    text_w = fm.horizontalAdvance(text)
    has_icon = kind in ("loading", "done", "error", "empty", "select", "hint")
    icon_w = 20.0 if has_icon else 0.0
    gap = 10.0 if has_icon else 0.0
    pad_l, pad_r = 19.0, 22.0
    width = min(max(200.0, text_w + pad_l + pad_r + icon_w + gap), widget_w - 40.0)
    x = (widget_w - width) / 2.0
    y = top

    # 轻微外发光 + 卡片
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(0, 0, 0, int(55 * opacity)))
    painter.drawRoundedRect(QRectF(x - 1, y + 3, width + 2, height + 2), height / 2, height / 2)
    path = QPainterPath()
    path.addRoundedRect(QRectF(x, y, width, height), height / 2, height / 2)
    painter.fillPath(path, QColor(16, 18, 30, int(238 * opacity)))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(255, 255, 255, int(38 * opacity)), 1.0))
    painter.drawPath(path)

    cx = x + pad_l + icon_w / 2.0
    cy = y + height / 2.0

    if kind == "loading":
        r = 7.0
        pen = QPen(QColor("#98A2FF"), 2.3)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r), int(spinner_angle * 16), int(250 * 16))
    elif kind == "done":
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(45, 212, 167))
        painter.drawEllipse(QPointF(cx, cy), 8.5, 8.5)
        pen = QPen(QColor(9, 30, 26), 1.9)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.drawLine(QPointF(cx - 3.8, cy + 0.2), QPointF(cx - 1.0, cy + 3.0))
        painter.drawLine(QPointF(cx - 1.0, cy + 3.0), QPointF(cx + 4.0, cy - 2.8))
    elif kind == "error":
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 180, 84))
        painter.drawEllipse(QPointF(cx, cy), 8.5, 8.5)
        painter.setPen(QPen(QColor(45, 28, 5), 2.0))
        painter.drawLine(QPointF(cx, cy - 4.2), QPointF(cx, cy + 0.8))
        painter.drawPoint(QPointF(cx, cy + 4.1))
    elif kind == "empty":
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(125, 211, 252))
        painter.drawEllipse(QPointF(cx, cy), 8.5, 8.5)
        painter.setPen(QPen(QColor(10, 28, 40), 1.8))
        painter.drawLine(QPointF(cx, cy - 3.5), QPointF(cx, cy + 1.0))
        painter.drawPoint(QPointF(cx, cy + 3.8))
    elif kind == "select":
        pen = QPen(QColor("#A5B4FC"), 2.0)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawLine(QPointF(cx - 6, cy - 6), QPointF(cx - 6, cy + 6))
        painter.drawLine(QPointF(cx - 6, cy - 6), QPointF(cx + 6, cy - 6))
        painter.drawLine(QPointF(cx + 6, cy + 6), QPointF(cx + 6, cy - 6))
        painter.drawLine(QPointF(cx + 6, cy + 6), QPointF(cx - 6, cy + 6))
    elif kind == "hint":
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(148, 163, 184, int(190 * opacity)))
        painter.drawEllipse(QPointF(cx, cy), 3.2, 3.2)

    painter.setFont(font)
    painter.setPen(QColor(245, 247, 255, int(248 * opacity)))
    tx = x + pad_l + icon_w + gap
    painter.drawText(
        QRectF(tx, y, width - (tx - x) - pad_r, height),
        int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
        text,
    )


class FrozenOverlay(QWidget):
    """整屏冻结画面 + 顶部提示胶囊。"""

    close_requested = Signal()

    def __init__(self, screen, image: QImage, show_hud: bool = True):
        super().__init__(None, _OVERLAY_FLAGS)
        self.setWindowTitle("StillTranslate Frozen Overlay")
        self.screen_ref = screen
        self._image = image
        self._show_hud = show_hud
        self._hud_text = "正在识别屏幕文字…"
        self._hud_kind = "loading"
        self._spinner_angle = 0
        self._opacity = 1.0
        self._faded = False
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setMouseTracking(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setScreen(screen)
        self.setGeometry(screen.geometry())
        self._timer = QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._tick)
        self._fade_timer = QTimer(self)
        self._fade_timer.setSingleShot(True)
        self._fade_timer.timeout.connect(self._apply_fade)

    # -------- public
    def start(self):
        self.show()
        self.raise_()
        self.update()

    def set_image(self, image: QImage):
        self._image = image
        self.update()

    def set_hud(self, kind: str, text: str):
        self._hud_kind = kind
        self._hud_text = text
        self._opacity = 1.0
        self._faded = False
        self._fade_timer.stop()
        if kind == "loading":
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()
            self._spinner_angle = 0
            self._fade_timer.start(6500)
        self.update()

    def update_hud_text(self, text: str):
        self._hud_text = text
        self.update()

    # -------- paint
    def _tick(self):
        self._spinner_angle = (self._spinner_angle + 11) % 360
        self.update()

    def _apply_fade(self):
        if self._hud_kind != "loading":
            self._faded = True
            self._opacity = 0.70
            self.update()

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            painter.drawImage(self.rect(), self._image)
            if self._show_hud and self._hud_text:
                # 识别/翻译中的提示在顶部；结果提示移到底部居中，尽量不遮住正文和导航
                if self._hud_kind in ("done", "error", "empty", "hint"):
                    h = 42.0 if self._hud_kind in ("hint",) else 46.0
                    top = float(self.height()) - h - 22.0
                else:
                    h = 46.0
                    top = 24.0
                _draw_capsule(
                    painter,
                    float(self.width()),
                    top,
                    self._hud_text,
                    self._hud_kind,
                    self._spinner_angle,
                    self._opacity,
                    h,
                )
        finally:
            painter.end()

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.RightButton:
            self.close_requested.emit()
            event.accept()
            return
        event.accept()

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() in (Qt.Key.Key_Escape,):
            self.close_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event):  # noqa: N802
        self._timer.stop()
        self._fade_timer.stop()
        super().closeEvent(event)


class RegionSelectOverlay(QWidget):
    """拖选一块区域。冻结截图、变暗背景，选中处恢复高亮。"""

    selected = Signal(object, object)  # overlay, QRect (logical)
    cancelled = Signal()

    def __init__(self, screen, image: QImage):
        super().__init__(None, _OVERLAY_FLAGS)
        self.setWindowTitle("StillTranslate RegionSelect Overlay")
        self.screen_ref = screen
        self._image = image
        self._origin: QPoint | None = None
        self._selection: QRect | None = None
        self._dragging = False
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setScreen(screen)
        self.setGeometry(screen.geometry())

    def start(self):
        self.show()
        self.raise_()
        self.update()

    def _finish(self):
        self._dragging = False
        try:
            self.releaseMouse()
        except Exception:
            pass
        self._origin = None

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            painter.drawImage(self.rect(), self._image)
            painter.fillRect(self.rect(), QColor(7, 9, 18, 142))
            sel = self._selection
            if sel is not None and sel.width() > 0 and sel.height() > 0:
                # 选区内显示原亮度画面
                painter.save()
                painter.setClipRect(sel)
                painter.drawImage(self.rect(), self._image)
                painter.restore()
                # 细亮边 + 角标
                pen = QPen(QColor("#93C5FD"), 1.6)
                pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(QRectF(sel).adjusted(0.5, 0.5, -0.5, -0.5))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#E0F2FE"))
                hs = 5.0
                for px, py in (
                    (sel.left(), sel.top()),
                    (sel.right() + 1, sel.top()),
                    (sel.left(), sel.bottom() + 1),
                    (sel.right() + 1, sel.bottom() + 1),
                ):
                    painter.drawRect(QRectF(px - hs / 2, py - hs / 2, hs, hs))
                # 尺寸小标签
                label = f"{sel.width()} × {sel.height()}"
                font = _ui_font(12, QFont.Weight.Medium)
                fm = QFontMetricsF(font)
                lw = fm.horizontalAdvance(label) + 20
                lh = 28
                lx = min(self.width() - lw - 8, sel.right() - lw + 2)
                lx = max(8.0, lx)
                ly = sel.bottom() + 10
                if ly + lh > self.height() - 6:
                    ly = sel.bottom() - lh - 10
                painter.setPen(QColor(255, 255, 255, 28))
                painter.setBrush(QColor(13, 16, 28, 230))
                painter.drawRoundedRect(QRectF(lx, ly, lw, lh), 8, 8)
                painter.setFont(font)
                painter.setPen(QColor("#EAF2FF"))
                painter.drawText(QRectF(lx, ly, lw, lh), int(Qt.AlignmentFlag.AlignCenter), label)
            else:
                # 十字参考线（鼠标位置）
                pass

            _draw_capsule(
                painter,
                float(self.width()),
                24.0,
                "拖动框选要翻译的区域  ·  Esc 取消",
                "select",
                0,
                1.0,
                44.0,
            )
        finally:
            painter.end()

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.RightButton:
            self.cancelled.emit()
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._origin = event.position().toPoint()
            self._selection = QRect(self._origin, QSize(0, 0))
            self._dragging = True
            try:
                self.grabMouse()
            except Exception:
                pass
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._dragging and self._origin is not None:
            pos = event.position().toPoint()
            pos.setX(max(0, min(self.width() - 1, pos.x())))
            pos.setY(max(0, min(self.height() - 1, pos.y())))
            rect = QRect(self._origin, pos).normalized()
            self._selection = rect.intersected(self.rect())
            self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            if self._origin is not None:
                pos = event.position().toPoint()
                pos.setX(max(0, min(self.width(), pos.x())))
                pos.setY(max(0, min(self.height(), pos.y())))
                rect = QRect(self._origin, pos).normalized().intersected(self.rect())
            else:
                rect = QRect()
            self._selection = rect
            self._finish()
            if rect.width() >= 16 and rect.height() >= 12:
                self.selected.emit(self, rect)
            else:
                self._selection = None
                self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event):  # noqa: N802
        self._finish()
        super().closeEvent(event)

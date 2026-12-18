"""主界面：无边框深色卡片、两个大按钮、语言选择与状态。"""
from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QComboBox,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import config

log = logging.getLogger(__name__)


def ui_font(px: int, weight=QFont.Weight.Normal, family: str | None = None) -> QFont:
    f = QFont()
    f.setFamilies([family] if family else ["Microsoft YaHei UI", "Segoe UI", "Microsoft YaHei"])
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


def load_icon() -> QPixmap:
    path = config.resource_dir() / "assets" / "icon.png"
    pm = QPixmap(str(path)) if path.exists() else QPixmap()
    return pm


class ActionCard(QWidget):
    clicked = Signal()

    def __init__(self, title: str, subtitle: str, hotkey: str, accent: str, kind: str):
        super().__init__()
        self._title = title
        self._subtitle = subtitle
        self._hotkey = hotkey
        self._accent = QColor(accent)
        self._kind = kind
        self._hover = False
        self._pressed = False
        self.setFixedHeight(112)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def enterEvent(self, event):  # noqa: N802
        self._hover = True
        self.update()

    def leaveEvent(self, event):  # noqa: N802
        self._hover = False
        self._pressed = False
        self.update()

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            self.update()
            event.accept()

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._pressed:
            self._pressed = False
            self.update()
            if self.rect().contains(event.position().toPoint()):
                self.clicked.emit()
            event.accept()

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            radius = 16.0
            # 卡片底
            grad = QLinearGradient(r.topLeft(), r.bottomRight())
            if self._hover:
                grad.setColorAt(0, QColor(255, 255, 255, 18))
                grad.setColorAt(1, QColor(255, 255, 255, 9))
            else:
                grad.setColorAt(0, QColor(255, 255, 255, 11))
                grad.setColorAt(1, QColor(255, 255, 255, 5))
            if self._pressed:
                grad.setColorAt(0, QColor(255, 255, 255, 8))
                grad.setColorAt(1, QColor(255, 255, 255, 4))
            p.setBrush(grad)
            border = QColor(self._accent)
            border.setAlpha(170 if self._hover else 42)
            p.setPen(QPen(border, 1.1))
            p.drawRoundedRect(r, radius, radius)
            # 悬浮时的左侧光条
            if self._hover:
                glow = QLinearGradient(r.left(), 0, r.left() + 220, 0)
                c = QColor(self._accent)
                c.setAlpha(34)
                glow.setColorAt(0, c)
                glow.setColorAt(1, QColor(self._accent.red(), self._accent.green(), self._accent.blue(), 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(glow)
                p.save()
                clip = QPainterPath()
                clip.addRoundedRect(r, radius, radius)
                p.setClipPath(clip)
                p.drawRect(QRectF(r.left(), r.top(), 240, r.height()))
                p.restore()

            # 图标徽章
            badge = QRectF(22, (self.height() - 48) / 2.0, 48, 48)
            accent_bg = QColor(self._accent)
            accent_bg.setAlpha(38 if not self._hover else 60)
            p.setPen(QPen(QColor(self._accent.red(), self._accent.green(), self._accent.blue(), 90), 1.0))
            p.setBrush(accent_bg)
            p.drawRoundedRect(badge, 14, 14)
            pen = QPen(QColor(self._accent).lighter(130), 2.1)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            cx, cy = badge.center().x(), badge.center().y()
            if self._kind == "fullscreen":
                # 四角取景框 + 中心译字
                a, b, L = 10.0, 10.0, 7.0
                for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
                    x, y = cx + sx * a, cy + sy * b
                    p.drawLine(QPointF(x, y), QPointF(x - sx * L, y))
                    p.drawLine(QPointF(x, y), QPointF(x, y - sy * L))
                f = ui_font(17, QFont.Weight.DemiBold)
                p.setFont(f)
                p.setPen(QColor(self._accent).lighter(150))
                p.drawText(badge, int(Qt.AlignmentFlag.AlignCenter), "译")
            else:
                # 虚线选区 + 光标箭头
                pen.setStyle(Qt.PenStyle.DashLine)
                p.setPen(pen)
                p.drawRoundedRect(QRectF(cx - 13, cy - 11, 21, 17), 3, 3)
                pen.setStyle(Qt.PenStyle.SolidLine)
                p.setPen(pen)
                p.setBrush(QColor(self._accent).lighter(140))
                arrow = QPainterPath()
                arrow.moveTo(cx + 1, cy - 2)
                arrow.lineTo(cx + 1, cy + 12)
                arrow.lineTo(cx + 5, cy + 8.3)
                arrow.lineTo(cx + 8.2, cy + 14)
                arrow.lineTo(cx + 11, cy + 12.7)
                arrow.lineTo(cx + 7.8, cy + 7)
                arrow.lineTo(cx + 13, cy + 6.8)
                arrow.closeSubpath()
                p.drawPath(arrow)

            # 标题 / 副标题
            p.setPen(QColor("#F4F6FC"))
            p.setFont(ui_font(18, QFont.Weight.DemiBold))
            text_left = 88.0
            p.drawText(QRectF(text_left, 25, self.width() - text_left - 170, 28),
                       int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), self._title)
            p.setPen(QColor("#96A2BC"))
            p.setFont(ui_font(12, QFont.Weight.Normal))
            p.drawText(QRectF(text_left, 56, self.width() - text_left - 150, 22),
                       int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), self._subtitle)

            # 热键胶囊
            key_font = ui_font(12, QFont.Weight.Medium, family="Segoe UI")
            fm = QFontMetricsF(key_font)
            key_text = self._hotkey
            kw = fm.horizontalAdvance(key_text) + 24.0
            kh = 30.0
            kx = self.width() - 20.0 - kw
            ky = (self.height() - kh) / 2.0
            kr = QRectF(kx, ky, kw, kh)
            p.setPen(QPen(QColor(255, 255, 255, 32), 1.0))
            p.setBrush(QColor(7, 10, 20, 125))
            p.drawRoundedRect(kr, 8, 8)
            p.setFont(key_font)
            p.setPen(QColor("#C9D3EC"))
            p.drawText(kr, int(Qt.AlignmentFlag.AlignCenter), key_text)
        finally:
            p.end()


class InfoPanel(QWidget):
    def __init__(self, lines: list[str]):
        super().__init__()
        self._lines = lines
        self.setFixedHeight(98)

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            p.setPen(QPen(QColor(255, 255, 255, 16), 1.0))
            p.setBrush(QColor(255, 255, 255, 7))
            p.drawRoundedRect(r, 14, 14)
            p.setFont(ui_font(12, QFont.Weight.Normal))
            dot_colors = ["#8FA6FF", "#6EE7D2", "#F4B26B"]
            for i, line in enumerate(self._lines):
                y = 17 + i * 24
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(dot_colors[i % len(dot_colors)]))
                p.drawEllipse(QPointF(22, y + 9), 2.6, 2.6)
                p.setPen(QColor("#A9B5CC"))
                p.drawText(QRectF(34, y, self.width() - 46, 20),
                           int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), line)
        finally:
            p.end()


class MainWindow(QWidget):
    def __init__(self, controller, cfg: dict):
        super().__init__()
        self.controller = controller
        self.cfg = cfg
        self.allow_close = False
        self._drag_offset: QPoint | None = None
        self.setWindowTitle(config.APP_NAME)
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(640, 594)
        self.setWindowIcon(self._load_window_icon())
        self._build_ui()
        self._refresh_hotkey_status()

    @staticmethod
    def _load_window_icon():
        from PySide6.QtGui import QIcon

        return QIcon(str(config.resource_dir() / "assets" / "icon.png"))

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(0)

        # ---- header
        header = QHBoxLayout()
        header.setContentsMargins(2, 0, 0, 0)
        header.setSpacing(12)
        icon_label = QLabel()
        icon_label.setFixedSize(46, 46)
        pm = load_icon()
        if not pm.isNull():
            dpr = self.devicePixelRatioF() or 1.0
            scaled = pm.scaled(int(46 * dpr), int(46 * dpr), Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
            scaled.setDevicePixelRatio(dpr)
            icon_label.setPixmap(scaled)
        header.addWidget(icon_label)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(1)
        title = QLabel("StillTranslate")
        title.setFont(ui_font(24, QFont.Weight.Bold))
        title.setStyleSheet("color: #F7F8FD; background: transparent;")
        sub = QLabel("定格译  ·  原位屏幕翻译")
        sub.setFont(ui_font(11, QFont.Weight.Normal))
        sub.setStyleSheet("color: #8996B3; background: transparent; letter-spacing: 0.3px;")
        title_col.addWidget(title)
        title_col.addWidget(sub)
        header.addLayout(title_col)
        header.addStretch(1)

        btn_min = QPushButton("—")
        btn_close = QPushButton("✕")
        for b in (btn_min, btn_close):
            b.setFixedSize(30, 30)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFont(ui_font(12, QFont.Weight.Normal, family="Segoe UI"))
            b.setStyleSheet(
                "QPushButton { color: #A9B4CE; background: rgba(255,255,255,8); border: none; border-radius: 15px; }"
                "QPushButton:hover { color: #FFFFFF; background: rgba(255,255,255,24); }"
                "QPushButton:pressed { background: rgba(255,255,255,40); }"
            )
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_min.clicked.connect(self.showMinimized)
        btn_close.clicked.connect(self.hide_to_tray)
        header.addWidget(btn_min)
        header.addWidget(btn_close, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(header)
        root.addSpacing(22)

        # ---- action cards
        self.card_full = ActionCard(
            "整屏冻结翻译",
            "冻结当前所有屏幕，把外语文字原地换成译文",
            self.cfg.get("hotkey_fullscreen", "Ctrl+Alt+Z"),
            "#8B7CFF",
            "fullscreen",
        )
        self.card_region = ActionCard(
            "框选区域翻译",
            "只框选一块区域，冻结画面并原位替换其中的文字",
            self.cfg.get("hotkey_region", "Ctrl+Alt+X"),
            "#38D3E8",
            "region",
        )
        self.card_full.clicked.connect(lambda: self.trigger("fullscreen"))
        self.card_region.clicked.connect(lambda: self.trigger("region"))
        root.addWidget(self.card_full)
        root.addSpacing(12)
        root.addWidget(self.card_region)
        root.addSpacing(20)

        # ---- language row
        lang_row = QHBoxLayout()
        lang_row.setContentsMargins(4, 0, 4, 0)
        lang_row.setSpacing(10)
        lbl = QLabel("译成")
        lbl.setFont(ui_font(13, QFont.Weight.Medium))
        lbl.setStyleSheet("color: #C4CEE4; background: transparent;")
        lang_row.addWidget(lbl)

        self.lang_combo = QComboBox()
        self.lang_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lang_combo.setFont(ui_font(13, QFont.Weight.Normal))
        self.lang_combo.setFixedHeight(36)
        self.lang_combo.setMinimumWidth(190)
        for code, cn, native in config.TARGET_LANGUAGES:
            label = cn if cn == native else f"{cn}  {native}"
            self.lang_combo.addItem(label, code)
        idx = self.lang_combo.findData(self.cfg.get("target_language", "zh-CN"))
        if idx >= 0:
            self.lang_combo.setCurrentIndex(idx)
        arrow = (config.resource_dir() / "assets" / "chevron.png").as_posix()
        self.lang_combo.setStyleSheet(
            "QComboBox { color: #F1F4FB; background: rgba(255,255,255,13);"
            " border: 1px solid rgba(255,255,255,24); border-radius: 10px; padding: 4px 34px 4px 14px; }"
            "QComboBox:hover { border-color: rgba(147,197,253,150); background: rgba(255,255,255,18); }"
            "QComboBox:focus { border-color: rgba(147,197,253,190); }"
            "QComboBox::drop-down { border: none; width: 30px; }"
            f"QComboBox::down-arrow {{ image: url({arrow}); width: 12px; height: 12px; }}"
            "QComboBox QAbstractItemView { color: #E8EDF9; background-color: #161D30;"
            " selection-background-color: #3D4A86; selection-color: #FFFFFF;"
            " border: 1px solid rgba(255,255,255,26); outline: 0; padding: 5px; }"
        )
        view = self.lang_combo.view()
        view.setSpacing(2)
        view.setFont(ui_font(13, QFont.Weight.Normal))
        self.lang_combo.currentIndexChanged.connect(self._on_language_changed)
        lang_row.addWidget(self.lang_combo)
        lang_row.addStretch(1)
        auto_lbl = QLabel("源语言 · 自动识别")
        auto_lbl.setFont(ui_font(12, QFont.Weight.Normal))
        auto_lbl.setStyleSheet("color: #8591AC; background: transparent;")
        lang_row.addWidget(auto_lbl)
        root.addLayout(lang_row)
        root.addSpacing(16)

        # ---- info
        self.info_panel = InfoPanel([
            "只原位替换界面文字；照片、封面上的艺术字默认保留原样",
            "Esc 或鼠标右键立即恢复原画面，不改动底层应用",
            "关闭窗口不退出，缩到系统托盘随时待命",
        ])
        root.addWidget(self.info_panel)
        root.addStretch(1)

        # ---- footer
        footer = QHBoxLayout()
        footer.setContentsMargins(4, 0, 4, 0)
        footer.setSpacing(6)
        self.status_dot = QLabel("●")
        self.status_dot.setFont(ui_font(9, QFont.Weight.Normal))
        self.status_dot.setStyleSheet("color: #4ADE80; background: transparent;")
        footer.addWidget(self.status_dot)
        self.status_label = QLabel("就绪 · 本地 OCR · 文字在线翻译")
        self.status_label.setFont(ui_font(11, QFont.Weight.Normal))
        self.status_label.setStyleSheet("color: #8D9AB4; background: transparent;")
        footer.addWidget(self.status_label)
        footer.addStretch(1)
        ver = QLabel(f"v{config.VERSION}")
        ver.setFont(ui_font(11, QFont.Weight.Normal, family="Segoe UI"))
        ver.setStyleSheet("color: #5F6C88; background: transparent;")
        footer.addWidget(ver)
        root.addSpacing(10)
        root.addLayout(footer)

    # ---------------------------------------------------------- background
    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            path = QPainterPath()
            path.addRoundedRect(rect, 22, 22)
            p.setClipPath(path)
            bg = QLinearGradient(rect.topLeft(), rect.bottomRight())
            bg.setColorAt(0.0, QColor("#0E1425"))
            bg.setColorAt(0.55, QColor("#0E1421"))
            bg.setColorAt(1.0, QColor("#121A2D"))
            p.fillRect(rect, bg)
            # 顶部右侧紫色光晕
            g1 = QRadialGradient(QPointF(rect.right() - 40, rect.top() + 30), 330)
            g1.setColorAt(0.0, QColor(109, 93, 252, 100))
            g1.setColorAt(0.45, QColor(109, 93, 252, 28))
            g1.setColorAt(1.0, QColor(109, 93, 252, 0))
            p.fillRect(rect, g1)
            # 左下青色微光
            g2 = QRadialGradient(QPointF(rect.left() + 30, rect.bottom() - 10), 280)
            g2.setColorAt(0.0, QColor(34, 211, 238, 38))
            g2.setColorAt(1.0, QColor(34, 211, 238, 0))
            p.fillRect(rect, g2)
            # 细网格装饰（极淡的点）
            p.setPen(QPen(QColor(255, 255, 255, 9), 1.0))
            for y in range(0, self.height(), 24):
                for x in range(0, self.width(), 24):
                    p.drawPoint(x, y)
            p.setClipping(False)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(255, 255, 255, 26), 1.0))
            p.drawRoundedRect(rect, 22, 22)
        finally:
            p.end()

    # ---------------------------------------------------------- window dragging
    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() <= 86:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    # ---------------------------------------------------------- actions
    def trigger(self, mode: str):
        visible = self.isVisible()
        if mode == "fullscreen":
            self.hide() if visible else None
            self.controller.start_fullscreen(restore_main=visible)
        else:
            self.hide() if visible else None
            self.controller.start_region(restore_main=visible)

    def _on_language_changed(self, index: int):
        code = self.lang_combo.itemData(index)
        if not code:
            return
        self.cfg["target_language"] = code
        config.save_config(self.cfg)
        self.flash_status(f"译文语言已切换为 {config.LANG_LABEL.get(code, code)}")

    def flash_status(self, text: str, ms: int = 2600):
        self.status_label.setText(text)
        QTimer.singleShot(ms, self._restore_status)

    def _restore_status(self):
        if getattr(self, "hotkey_ok", None) and not all(self.hotkey_ok.values()):
            self.set_status("部分快捷键被占用；仍可点击上方按钮或托盘菜单使用", ok=False)
        else:
            self.set_status("就绪 · 本地 OCR · 文字在线翻译")

    def _refresh_hotkey_status(self):
        ok = getattr(self.controller, "hotkey_ok", {})
        if not all(ok.values()):
            self.set_status("部分快捷键被其他程序占用；可点击上方按钮或托盘菜单", ok=False)
        else:
            self.set_status("就绪 · 本地 OCR · 文字在线翻译")

    def set_status(self, text: str, ok: bool = True):
        self.status_label.setText(text)
        self.status_dot.setStyleSheet(f"color: {'#4ADE80' if ok else '#FBBF24'}; background: transparent;")

    def hide_to_tray(self):
        self.hide()

    def show_main(self):
        self.show()
        self.raise_()
        self.activateWindow()
        # 让无边框窗口居中（首次显示）
        if not getattr(self, "_positioned", False):
            screen = self.screen() or self.controller.app.primaryScreen()
            if screen is not None:
                geo = screen.availableGeometry()
                self.move(geo.center().x() - self.width() // 2, geo.center().y() - self.height() // 2)
            self._positioned = True

    def closeEvent(self, event):  # noqa: N802
        if self.allow_close:
            event.accept()
            return
        event.ignore()
        self.hide()

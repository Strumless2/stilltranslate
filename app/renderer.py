"""原位重绘：估计原文字颜色/底色，擦除原文字，按原位置框拟合、排版并绘制译文。

思路借鉴 STranslate 的 ImageTranslateTextOverlayLayout / ImageTranslateOverlay：
以 OCR 行为单位擦除、按原行高确定字号上限、单行放不下时扩展到多行。
此处实际擦除改用截图里的真实底色（并加入纹理背景 inpainting），而不是主题白/黑块。
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QPainter,
    QTextLayout,
    QTextOption,
)

from .layout import BBox, TextBlock

log = logging.getLogger(__name__)


# ------------------------------------------------------------ image helpers
def qimage_to_numpy(image: QImage) -> np.ndarray:
    img = image.convertToFormat(QImage.Format.Format_RGB888)
    w, h = img.width(), img.height()
    bpl = img.bytesPerLine()
    buf = np.frombuffer(img.constBits(), dtype=np.uint8, count=bpl * h).reshape(h, bpl)
    return buf[:, : w * 3].reshape(h, w, 3).copy()


def numpy_to_qimage(rgb: np.ndarray) -> QImage:
    arr = np.ascontiguousarray(rgb)
    h, w = arr.shape[:2]
    qimg = QImage(arr.data, w, h, w * 3, QImage.Format.Format_RGB888)
    return qimg.copy()


# ------------------------------------------------------------ style
@dataclass
class BlockStyle:
    bg: tuple[int, int, int]
    fg: tuple[int, int, int]
    uniform: bool
    uniform_ratio: float   # 与主背景色距离 <= 16 的像素占比（严格口径，用于判断是否纯色背景）


def _luminance(rgb) -> float:
    r, g, b = [float(x) / 255.0 for x in rgb]
    r, g, b = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in (r, g, b))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a, b) -> float:
    la, lb = _luminance(a), _luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def _int_bounds(block: TextBlock, w: int, h: int) -> tuple[int, int, int, int]:
    x0 = max(0, int(math.floor(block.bbox.x0)))
    y0 = max(0, int(math.floor(block.bbox.y0)))
    x1 = min(w, int(math.ceil(block.bbox.x1)))
    y1 = min(h, int(math.ceil(block.bbox.y1)))
    return x0, y0, x1, y1


def estimate_style(img: np.ndarray, block: TextBlock) -> BlockStyle:
    """估计文字块的主背景色、文字颜色，以及背景是否接近纯色。"""
    h, w = img.shape[:2]
    x0, y0, x1, y1 = _int_bounds(block, w, h)
    if x1 <= x0 or y1 <= y0:
        return BlockStyle((255, 255, 255), (0, 0, 0), True, 1.0)
    pix = img[y0:y1, x0:x1].reshape(-1, 3).astype(np.int32)
    # 5 bit/通道量化后找众数颜色
    q = pix >> 3
    keys = (q[:, 0] << 10) | (q[:, 1] << 5) | q[:, 2]
    counts = np.bincount(keys, minlength=32768)
    domkey = int(counts.argmax())
    bg = np.median(pix[keys == domkey], axis=0).astype(np.float32)
    dist = np.sqrt(((pix.astype(np.float32) - bg) ** 2).sum(axis=1))
    within = dist <= 30.0
    ratio = float(within.mean()) if within.size else 1.0
    if within.any():
        bg = np.median(pix[within], axis=0).astype(np.float32)
        dist = np.sqrt(((pix.astype(np.float32) - bg) ** 2).sum(axis=1))
    # 用更严格的距离（<=16）衡量「背景有多平」：真实的纯色 UI 背景通常仍有 55%~90%
    # 的像素落在附近；照片/封面渐变上这个比例会明显下降，从而避免把艺术字当界面文字擦掉。
    # 之前 28 的宽松口径会把深色封面上的浅色副标题（约 70%）误判为纯色背景。
    ratio = float((dist <= 16.0).mean())
    bg_i = tuple(int(round(v)) for v in bg)
    # 前景色：离背景最远的那部分像素（避免取到抗锯齿过渡色）
    if dist.size:
        threshold = max(40.0, float(np.percentile(dist, 96.5)))
        cand = pix[dist >= threshold]
        if len(cand) == 0:
            cand = pix[np.argsort(dist)[-max(1, len(pix) // 100):]]
        fg = np.median(cand, axis=0)
    else:
        fg = np.array([0, 0, 0], dtype=np.float32)
    fg_i = tuple(int(round(v)) for v in fg)
    if _contrast(bg_i, fg_i) < 2.6:
        fg_i = (245, 245, 245) if _luminance(bg_i) < 0.45 else (18, 18, 22)
    return BlockStyle(bg_i, fg_i, ratio >= 0.52, ratio)


def estimate_ink_height(img: np.ndarray, block: TextBlock, style: BlockStyle) -> float:
    """用截图像素测量原文真实墨迹高度。

    RapidOCR 的检测框会多带行距（有时接近字号的 1.5 倍），直接拿框高当字号会让
    译文大得溢出去。这里统计每行内明显偏离背景色的像素，取有墨迹的行跨度。
    """
    h, w = img.shape[:2]
    bg = np.array(style.bg, dtype=np.float32)
    fg = np.array(style.fg, dtype=np.float32)
    contrast = float(np.sqrt(((fg - bg) ** 2).sum()))
    thr = max(34.0, min(160.0, contrast * 0.38))
    heights: list[float] = []
    for line in block.lines:
        x0 = max(0, int(math.floor(line.bbox.x0)))
        y0 = max(0, int(math.floor(line.bbox.y0)))
        x1 = min(w, int(math.ceil(line.bbox.x1)))
        y1 = min(h, int(math.ceil(line.bbox.y1)))
        if x1 - x0 < 2 or y1 - y0 < 2:
            continue
        region = img[y0:y1, x0:x1].astype(np.float32)
        dist = np.sqrt(((region - bg) ** 2).sum(axis=2))
        mask = dist > thr
        row_counts = mask.sum(axis=1)
        need = max(2, int(round((x1 - x0) * 0.006)))
        rows = np.where(row_counts >= need)[0]
        if rows.size == 0:
            continue
        # 排除零星噪点行：取连续有墨迹的最大片段
        runs: list[tuple[int, int]] = []
        start = int(rows[0])
        prev = int(rows[0])
        for r in rows[1:]:
            r = int(r)
            if r - prev > 2:
                runs.append((start, prev))
                start = r
            prev = r
        runs.append((start, prev))
        best = max(runs, key=lambda t: t[1] - t[0])
        heights.append(float(best[1] - best[0] + 1))
    if heights:
        return float(np.median(np.array(heights, dtype=np.float32)))
    # 兜底：一般 OCR 框比字高 30% 左右
    return max(8.0, block.line_height * 0.72)


def erase_rect_px(block: TextBlock, img_w: int, img_h: int, extra_bottom: int = 0) -> tuple[int, int, int, int]:
    pad = max(2, min(8, int(round(block.line_height * 0.06))))
    x0 = max(0, int(math.floor(block.bbox.x0)) - pad)
    y0 = max(0, int(math.floor(block.bbox.y0)) - pad)
    x1 = min(img_w, int(math.ceil(block.bbox.x1)) + pad)
    y1 = min(img_h, int(math.ceil(block.bbox.y1)) + pad + max(0, extra_bottom))
    return x0, y0, x1, y1


def compute_safe_extra(blocks: list[TextBlock], img_w: int, img_h: int) -> dict[int, int]:
    """计算每个文字块向下扩展可用空间（不撞到下方其它文字块）。"""
    result: dict[int, int] = {}
    for b in blocks:
        bx0, by0, bx1, base_y1 = erase_rect_px(b, img_w, img_h, 0)
        next_top = img_h
        for o in blocks:
            if o.id == b.id:
                continue
            if o.bbox.y0 >= base_y1 - 1 and o.bbox.x1 > bx0 and o.bbox.x0 < bx1:
                next_top = min(next_top, int(math.floor(o.bbox.y0)))
        gap = max(0, next_top - base_y1 - 1)
        cap = int(round(b.line_height * (2.2 if b.n_lines == 1 else 1.2)))
        result[b.id] = min(gap, cap)
    return result


# ------------------------------------------------------------ text fitting
_ALIGN = {
    "left": Qt.AlignmentFlag.AlignLeft,
    "center": Qt.AlignmentFlag.AlignHCenter,
    "right": Qt.AlignmentFlag.AlignRight,
}


def _make_font(families: list[str], px: int) -> QFont:
    f = QFont()
    f.setFamilies(families)
    f.setPixelSize(max(1, int(px)))
    f.setWeight(QFont.Weight.Normal)
    f.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    return f


@dataclass
class FitPlan:
    size: int
    single_line: bool
    layout_height: float
    lines: int


def _make_layout(text: str, font: QFont, width: float, alignment: Qt.AlignmentFlag):
    layout = QTextLayout(text, font)
    opt = QTextOption()
    opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    opt.setAlignment(alignment)
    layout.setTextOption(opt)
    layout.beginLayout()
    total_h = 0.0
    count = 0
    while True:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(max(1.0, width))
        # PySide 不会自动给手动 createLine 的行排版位置，必须逐行设置 y 坐标
        line.setPosition(QPointF(0.0, total_h))
        total_h += max(1.0, line.height())
        count += 1
        if count > 64:
            break
    layout.endLayout()
    return layout, total_h, count


def _single_width(text: str, font: QFont) -> float:
    return QFontMetricsF(font).horizontalAdvance(text)


def _fit_single_line(text: str, families: list[str], width: float, min_size: int, max_size: int) -> int | None:
    if _single_width(text, _make_font(families, max_size)) <= width + 0.5:
        return max_size
    if _single_width(text, _make_font(families, min_size)) > width + 0.5:
        return None
    lo, hi, best = min_size, max_size, min_size
    while lo <= hi:
        mid = (lo + hi) // 2
        if _single_width(text, _make_font(families, mid)) <= width + 0.5:
            best, lo = mid, mid + 1
        else:
            hi = mid - 1
    return best


def _fit_wrapped(text: str, families: list[str], width: float, height: float,
                 alignment: Qt.AlignmentFlag, min_size: int, max_size: int) -> FitPlan | None:
    # 先检查最小字号能否放下；不能则失败
    font = _make_font(families, min_size)
    _, th, _ = _make_layout(text, font, width, alignment)
    if th > height + 1.0:
        return None
    best_size, best_h, best_n = min_size, th, 1
    lo, hi = min_size, max_size
    while lo <= hi:
        mid = (lo + hi) // 2
        font = _make_font(families, mid)
        _, th, n = _make_layout(text, font, width, alignment)
        if th <= height + 1.0:
            best_size, best_h, best_n = mid, th, n
            lo = mid + 1
        else:
            hi = mid - 1
    return FitPlan(best_size, best_n == 1, best_h, best_n)


def _choose_alignment(block: TextBlock, text: str, wrapped: bool) -> Qt.AlignmentFlag:
    if wrapped and block.n_lines == 1 and len(text) <= 24:
        return Qt.AlignmentFlag.AlignHCenter
    return _ALIGN.get(block.align, Qt.AlignmentFlag.AlignLeft)


# ------------------------------------------------------------ painting
def _background_patch(img: np.ndarray, rect: tuple[int, int, int, int], style: BlockStyle) -> np.ndarray:
    x0, y0, x1, y1 = rect
    if style.uniform:
        return np.full((y1 - y0, x1 - x0, 3), style.bg, dtype=np.uint8)
    # 非纯色背景（照片、渐变）：整块做 inpaint，再用周边像素做略微羽化融合
    region = np.ascontiguousarray(img[y0:y1, x0:x1])
    mask = np.full((y1 - y0, x1 - x0), 255, dtype=np.uint8)
    try:
        patch = cv2.inpaint(region, mask, 5, cv2.INPAINT_TELEA)
    except Exception:  # noqa: BLE001
        patch = np.full_like(region, style.bg)
    return patch


def render_block(
    composite: QImage,
    original_rgb: np.ndarray,
    block: TextBlock,
    translated: str,
    families: list[str],
    safe_extra: int,
) -> bool:
    """擦除原文字并把译文画回 composite。成功返回 True。"""
    translated = translated.strip()
    if not translated:
        return False
    img_h, img_w = original_rgb.shape[:2]
    style = getattr(block, "_style", None)
    if style is None:
        style = estimate_style(original_rgb, block)

    base = erase_rect_px(block, img_w, img_h, 0)
    # 用实际墨迹高度（而不是宽松的 OCR 框高度）估计原字号，译文视觉大小才能与原文字匹配
    ink_h = estimate_ink_height(original_rgb, block, style)
    max_size = max(9, int(round(ink_h * 1.07)))
    min_size = max(8, int(round(max_size * 0.42)))

    def single_plan(width: float) -> FitPlan | None:
        s = _fit_single_line(translated, families, width, min_size, max_size)
        if s is None:
            return None
        align0 = _choose_alignment(block, translated, False)
        while s >= min_size:
            _, th, n = _make_layout(translated, _make_font(families, s), width, align0)
            if n == 1:
                return FitPlan(s, True, th, n)
            s -= 1
        return None

    def attempt(rect) -> FitPlan | None:
        w, h = rect[2] - rect[0], rect[3] - rect[1]
        # 单行优先：原文本多行时若只缩一点就能排成一行（避免中文标题 9+1 的孤字），就用单行
        sp = single_plan(w)
        if sp is not None:
            ratio_needed = 0.72 if block.n_lines > 1 else 0.68
            if block.n_lines == 1 or sp.size >= max_size * ratio_needed:
                return sp
        align = _choose_alignment(block, translated, True)
        return _fit_wrapped(translated, families, w, h, align, min_size, max_size)

    plan: FitPlan | None = None
    rect = base
    plan = attempt(base)
    # 放不下则向下扩展（不撞到下方文字块），允许换行
    if plan is None and safe_extra > 0:
        ext = erase_rect_px(block, img_w, img_h, safe_extra)
        plan = attempt(ext)
        if plan is not None:
            # 只占用需要的向下高度，尽量少擦除背景
            pad_y = max(2, min(8, int(round(block.line_height * 0.06))))
            need_h = int(math.ceil(plan.layout_height)) + 2 * pad_y + 2
            final_y1 = min(ext[3], max(base[3], base[1] + need_h))
            rect = (base[0], base[1], base[2], final_y1)
            align = _choose_alignment(block, translated, True)
            plan2 = _fit_wrapped(translated, families, rect[2] - rect[0], rect[3] - rect[1], align, min_size, max_size)
            if plan2 is not None:
                plan = plan2
    if plan is None:
        # 极小区域等极端情况：按最小字号兜底一次，仍然失败则放弃此块
        rect = base
        if rect[2] - rect[0] < 2 or rect[3] - rect[1] < 2:
            return False
        align = _choose_alignment(block, translated, True)
        _, th, n = _make_layout(translated, _make_font(families, min_size), rect[2] - rect[0], align)
        plan = FitPlan(min_size, n == 1, th, n)

    x0, y0, x1, y1 = rect
    w, h = x1 - x0, y1 - y0
    if w <= 0 or h <= 0:
        return False

    patch = _background_patch(original_rgb, rect, style)
    patch_img = numpy_to_qimage(patch)
    # 防御：确保按物理像素绘制，不叠加设备缩放
    composite.setDevicePixelRatio(1.0)

    painter = QPainter(composite)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        # 移除原文字（纯色：真实底色填充；纹理：inpaint）
        painter.drawImage(int(x0), int(y0), patch_img)
        # 组织文字绘制
        wrapped_mode = not plan.single_line
        align = _choose_alignment(block, translated, wrapped_mode)
        font = _make_font(families, plan.size)
        layout, total_h, n = _make_layout(translated, font, w, align)
        # 垂直居中；单行时以行盒居中（qt 行高含少量 leading）
        target_center_y = y0 + h / 2.0
        y_draw = target_center_y - total_h / 2.0
        if wrapped_mode:
            painter.save()
            painter.setClipRect(QRectF(x0, y0 - 0.5, w, h + 1.0))
        painter.setPen(QColor(*style.fg))
        layout.draw(painter, QPointF(x0, y_draw))
        if wrapped_mode:
            painter.restore()
    finally:
        painter.end()
    return True

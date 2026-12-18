"""OCR 版面分析。

大量借鉴 STranslate 的 OcrLayoutAnalyzer（MIT 许可，Copyright © 2022 zggsong）：
先把 OCR 碎片拼成视觉行，再恢复段落，避免逐行翻译造成上下文丢失；
结合行距、对齐、缩进、列表标记、句末标点等启发式判断段落边界。
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass, field


# ---------------------------------------------------------------- geometry
@dataclass
class BBox:
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def w(self) -> float:
        return max(0.0, self.x1 - self.x0)

    @property
    def h(self) -> float:
        return max(0.0, self.y1 - self.y0)

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2

    def union(self, other: "BBox") -> "BBox":
        return BBox(min(self.x0, other.x0), min(self.y0, other.y0),
                    max(self.x1, other.x1), max(self.y1, other.y1))


def union_bbox(boxes: list[BBox]) -> BBox:
    return BBox(min(b.x0 for b in boxes), min(b.y0 for b in boxes),
                max(b.x1 for b in boxes), max(b.y1 for b in boxes))


@dataclass
class OcrItem:
    text: str
    score: float
    bbox: BBox
    points: list[list[float]] = field(default_factory=list)


@dataclass
class LineSegment:
    text: str
    bbox: BBox
    items: list[OcrItem]
    has_row_peers: bool = False


@dataclass
class TextBlock:
    id: int
    text: str
    lines: list[LineSegment]
    bbox: BBox
    line_height: float
    align: str = "left"  # left / center / right

    @property
    def n_lines(self) -> int:
        return len(self.lines)


# ---------------------------------------------------------------- text helpers
_CJK_RANGES = (
    (0x2E80, 0x2FFF),    # CJK radicals
    (0x3000, 0x303F),    # CJK punctuation
    (0x3040, 0x30FF),    # kana
    (0x3400, 0x4DBF),
    (0x4E00, 0x9FFF),
    (0xAC00, 0xD7AF),    # Hangul
    (0xF900, 0xFAFF),
    (0xFF00, 0xFFEF),    # full width forms
    (0x20000, 0x2FA1F),
)


def is_cjk(ch: str) -> bool:
    o = ord(ch)
    return any(a <= o <= b for a, b in _CJK_RANGES)


def _is_latin_letter(ch: str) -> bool:
    return ("a" <= ch <= "z") or ("A" <= ch <= "Z")


def _is_lower_latin(ch: str) -> bool:
    return "a" <= ch <= "z"


_NO_SPACE_BEFORE = set(",.;:!?%)]}»”’…。，、；：！？）】》」』")
_NO_SPACE_AFTER = set("([{«“‘（【《「『")


def needs_space(previous: str, current: str) -> bool:
    if not previous or not current:
        return False
    left, right = previous[-1], current[0]
    if left.isspace() or right.isspace():
        return False
    if is_cjk(left) or is_cjk(right):
        # 数字/英文紧邻 CJK 保持原样即可；用空格分隔反而突兀
        return False
    if right in _NO_SPACE_BEFORE or left in _NO_SPACE_AFTER:
        return False
    if left in ",;:!?." and (right.isalnum() or right in "\"'([{"):
        return True
    if left in "\"')]}»”’" and right.isalnum():
        return True
    if not (left.isalnum() or right.isalnum()):
        return False
    return True


def should_merge_hyphenated(previous: str, current: str) -> bool:
    if len(previous) < 2 or not current or not current.strip():
        return False
    return (
        previous[-1] == "-"
        and _is_latin_letter(previous[-2])
        and _is_latin_letter(current[0])
        and _is_lower_latin(current[0])
    )


def join_line_texts(parts: list[str]) -> str:
    if not parts:
        return ""
    out = parts[0].strip()
    for nxt in parts[1:]:
        nxt = nxt.strip()
        if not nxt:
            continue
        if should_merge_hyphenated(out, nxt):
            out = out[:-1] + nxt
        elif needs_space(out, nxt):
            out = out + " " + nxt
        else:
            out = out + nxt
    return out


def _ends_with_sentence_ending(text: str) -> bool:
    for ch in reversed(text):
        if ch.isspace() or ch in "\"'”’)]}":
            continue
        return ch in ".!?;:。！？；：…"
    return False


def _has_sentence_ending(text: str) -> bool:
    return any(ch in ".!?;:。！？；：…" for ch in text)


def _starts_with_upper_latin(text: str) -> bool:
    for ch in text.lstrip():
        if ch in "\"'([{\u201c\u2018":
            continue
        return "A" <= ch <= "Z"
    return False


def _is_all_caps_heading(text: str) -> bool:
    """多个大写字母且完全不含小写字母：常见于标题/分类标签。"""
    letters = [ch for ch in text if ch.isalpha()]
    return len(letters) >= 3 and not any(ch.islower() for ch in letters) and sum(
        1 for ch in letters if ch.isupper()
    ) >= 3


def _try_ordered_list_number(text: str) -> int | None:
    s = text.lstrip()
    i = 0
    while i < len(s) and s[i].isdigit():
        i += 1
    if 0 < i < len(s) - 1 and s[i] in ".)、" and s[i + 1].isspace():
        try:
            return int(s[:i])
        except ValueError:
            return None
    return None


def is_list_start(text: str) -> bool:
    s = text.lstrip()
    if not s:
        return False
    if s[0] in "-*+•·●▪":
        return len(s) == 1 or s[1].isspace()
    return _try_ordered_list_number(s) is not None


def _is_numeric_metadata(text: str) -> bool:
    """下载量、年份、日期、纯数字徽标等——不应和相邻正文/标题合并成一段。"""
    letters = sum(1 for ch in text if ch.isalpha())
    digits = sum(1 for ch in text if ch.isdigit())
    if digits == 0:
        return False
    if letters == 0:
        return True
    # 如 "22 окт. 2026" / "3 дек. 2026" / "2026年12月18日"
    return digits >= 3 and digits >= letters * 1.5


def _looks_like_standalone_control(line: LineSegment) -> bool:
    if is_list_start(line.text):
        return False
    compact = line.text.replace(" ", "")
    if len(compact) > 14:
        return False
    if any(ch.isspace() for ch in line.text):
        return False
    width_ratio = line.bbox.w / max(line.bbox.h, 1.0)
    return width_ratio <= 6.2 and not _has_sentence_ending(line.text)


# ---------------------------------------------------------------- analysis
def items_from_ocr(
    boxes,
    texts,
    scores,
    full_w: int,
    full_h: int,
    offset: tuple[int, int] = (0, 0),
    min_score: float = 0.55,
) -> list[OcrItem]:
    """将 RapidOCR 输出转为带全屏坐标的 OcrItem。offset 为裁剪区域在全屏中的原点。"""
    items: list[OcrItem] = []
    if boxes is None or texts is None:
        return items
    ox, oy = offset
    for box, text, score in zip(boxes, texts, scores):
        text = str(text or "").strip()
        if not text:
            continue
        try:
            score = float(score)
        except Exception:
            score = 0.0
        if score < min_score:
            continue
        try:
            pts = [[float(p[0]) + ox, float(p[1]) + oy] for p in box]
        except Exception:
            continue
        if len(pts) < 4:
            continue
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        x0, x1 = max(0.0, min(xs)), min(float(full_w), max(xs))
        y0, y1 = max(0.0, min(ys)), min(float(full_h), max(ys))
        if x1 - x0 < 1 or y1 - y0 < 1:
            continue
        # 去掉明显属于图标噪声的孤立标点
        if len(text) <= 2 and not any(ch.isalnum() for ch in text):
            continue
        items.append(OcrItem(text=text, score=score, bbox=BBox(x0, y0, x1, y1), points=pts))
    return items


def _median(values) -> float:
    vals = [float(v) for v in values if v is not None]
    return float(statistics.median(vals)) if vals else 0.0


def _v_overlap_ratio(a: BBox, b: BBox) -> float:
    overlap = max(0.0, min(a.y1, b.y1) - max(a.y0, b.y0))
    return overlap / max(1.0, min(a.h, b.h))


def _h_overlap_ratio(a: BBox, b: BBox) -> float:
    overlap = max(0.0, min(a.x1, b.x1) - max(a.x0, b.x0))
    return overlap / max(1.0, min(a.w, b.w))


def _v_gap(top: BBox, bottom: BBox) -> float:
    return max(0.0, bottom.y0 - top.y1)


class _VisualRow:
    def __init__(self, item: OcrItem):
        self.items = [item]
        self.bbox = item.bbox

    def add(self, item: OcrItem) -> None:
        self.items.append(item)
        self.bbox = self.bbox.union(item.bbox)


def build_line_segments(items: list[OcrItem]) -> list[LineSegment]:
    rows: list[_VisualRow] = []
    for item in sorted(items, key=lambda it: (it.bbox.cy, it.bbox.x0)):
        best = None
        best_score = float("inf")
        for row in rows:
            # 不能用「联合 bbox 的垂直重叠」判断同一行：封面/图片里大号艺术字的
            # 高框会纵向跨过好几行，把远处侧栏的相邻两行误并进同一视觉行。
            # 改为和行内条目的中位中心/中位高度比较，只认真实对齐的片段。
            centers = sorted(it2.bbox.cy for it2 in row.items)
            heights = sorted(it2.bbox.h for it2 in row.items)
            n = len(row.items)
            row_center = centers[n // 2] if n % 2 else (centers[n // 2 - 1] + centers[n // 2]) / 2.0
            row_h = heights[n // 2] if n % 2 else (heights[n // 2 - 1] + heights[n // 2]) / 2.0
            center_delta = abs(row_center - item.bbox.cy)
            if center_delta <= 0.45 * min(row_h, item.bbox.h) and center_delta < best_score:
                best, best_score = row, center_delta
        if best is None:
            rows.append(_VisualRow(item))
        else:
            best.add(item)

    segments: list[LineSegment] = []
    for row in rows:
        row_items = sorted(row.items, key=lambda it: it.bbox.x0)
        line_h = max(1.0, _median([it.bbox.h for it in row_items]))
        groups: list[list[OcrItem]] = []
        group: list[OcrItem] = []
        for it in row_items:
            if group:
                prev = group[-1]
                gap = it.bbox.x0 - prev.bbox.x1
                # 同一视觉行里的 OCR 碎片才拼接；间距阈值过大会把相邻菜单项、
                # 标签和按钮误并成一个文字块。正常词间距约 0.2~0.4 倍行高。
                # 只有非常大的 OCR 碎片（实际是同一词/短语被拆开）才重新拼接。
                # 卡片标题之间、菜单项之间通常也有 10~40px 间隙，阈值必须保守：
                # 使用绝对行高 + 较窄框宽度比例，避免把并排的卡片/菜单/标签并成一句。
                max_inline_gap = max(
                    line_h * 0.22,
                    min(line_h * 0.5, min(prev.bbox.w, it.bbox.w) * 0.05),
                )
                # 放宽的检测框可能轻微重叠（如截断的卡片标题与下一列标题）；
                # 有重叠或间隙过大都保持为独立元素，绝不把它们拼成一句。
                if gap < 0 or gap > max_inline_gap:
                    groups.append(group)
                    group = []
            group.append(it)
        if group:
            groups.append(group)
        for g in groups:
            bbox = union_bbox([i.bbox for i in g])
            segments.append(
                LineSegment(
                    text=join_line_texts([i.text for i in g]),
                    bbox=bbox,
                    items=g,
                    has_row_peers=len(groups) > 1,
                )
            )
    segments.sort(key=lambda s: (s.bbox.y0, s.bbox.x0))
    return segments


def _estimate_normal_gap(segments: list[LineSegment], line_h: float) -> float:
    if len(segments) < 2:
        return 0.0
    ordered = sorted(segments, key=lambda s: (s.bbox.y0, s.bbox.x0))
    gaps: list[float] = []
    for prev, cur in zip(ordered, ordered[1:]):
        if _v_overlap_ratio(prev.bbox, cur.bbox) > 0.25:
            continue
        gaps.append(_v_gap(prev.bbox, cur.bbox))
    if not gaps:
        return 0.0
    normal = [g for g in gaps if g <= line_h * 0.65]
    if not normal:
        normal = sorted(gaps)[: max(1, len(gaps) // 2)]
    return _median(normal)


class _Paragraph:
    def __init__(self, line: LineSegment):
        self.lines: list[LineSegment] = [line]

    @property
    def last(self) -> LineSegment:
        return self.lines[-1]

    @property
    def body_left(self) -> float:
        if len(self.lines) == 1:
            return self.lines[0].bbox.x0
        return _median([ln.bbox.x0 for ln in self.lines[1:]])

    def is_short_line(self, line: LineSegment, line_h: float) -> bool:
        if len(self.lines) < 2:
            return False
        typical = _median([ln.bbox.w for ln in self.lines])
        return (
            typical >= line_h * 6
            and line.bbox.w <= typical * 0.72
            and typical - line.bbox.w >= line_h * 2.2
        )


class _Metrics:
    def __init__(self, line_h: float, normal_gap: float):
        self.h = line_h
        self.normal_gap = normal_gap


def _looks_like_grid_cell(seg: LineSegment, metrics: _Metrics) -> bool:
    if not seg.has_row_peers or is_list_start(seg.text) or _has_sentence_ending(seg.text):
        return False
    words = [w for w in seg.text.split(" ") if w]
    return len(words) <= 3 and len(seg.text) <= 32 and seg.bbox.w <= metrics.h * 7


def _looks_like_paragraph_break(
    paragraph: _Paragraph,
    previous: LineSegment,
    current: LineSegment,
    metrics: _Metrics,
    vertical_gap: float,
    horizontal_overlap: float,
    left_delta: float,
) -> bool:
    h = metrics.h
    if is_list_start(previous.text) or is_list_start(current.text):
        return False
    # 大写标题后面紧跟常规句子（副标题/说明）时，它们是不同层级的两块，
    # 不应合并成一个同字号段落（例如 "ВЫШЕДШИЕ НОВИНКИ ..." + "Наиболее ..."）。
    if _is_all_caps_heading(previous.text) and any(ch.islower() for ch in current.text):
        return True
    same_left_edge = left_delta <= h * 0.8
    current_is_indented = current.bbox.x0 > previous.bbox.x0 + h * 0.8
    current_returns_to_previous_left = current.bbox.x0 <= previous.bbox.x0 + h * 0.4
    body_left = paragraph.body_left
    previous_returns_to_body_left = previous.bbox.x0 <= body_left + h * 0.45
    indent = current.bbox.x0 - paragraph.body_left
    current_looks_like_first_line_indent = h * 0.55 <= indent <= h * 2.5
    previous_is_short = (
        previous.bbox.w <= current.bbox.w * 0.82
        or paragraph.is_short_line(previous, h)
    )

    if (
        previous_is_short
        and previous_returns_to_body_left
        and current_looks_like_first_line_indent
        and horizontal_overlap >= 0.35
    ):
        return True

    threshold = max(h * 0.72, min(metrics.normal_gap, h * 0.35) + h * 0.45)
    if vertical_gap <= threshold:
        return False
    if _ends_with_sentence_ending(previous.text) and (same_left_edge or current_is_indented):
        return True
    if _starts_with_upper_latin(current.text) and (same_left_edge or current_looks_like_first_line_indent):
        return True
    return previous_is_short and current_returns_to_previous_left and horizontal_overlap >= 0.45


def _can_append(paragraph: _Paragraph, current: LineSegment, metrics: _Metrics) -> float | None:
    previous = paragraph.last
    h = metrics.h
    vertical_gap = _v_gap(previous.bbox, current.bbox)
    if vertical_gap > h * 1.05:
        return None
    if is_list_start(current.text):
        return None
    # 下载量/日期/年份常紧贴标题下方：它们各自是独立信息，不能并入上一段
    if _is_numeric_metadata(current.text) or _is_numeric_metadata(previous.text):
        return None
    if is_list_start(previous.text) and current.bbox.x0 > previous.bbox.x0 + h * 0.8:
        return 0.95
    # 段落内各行字号一致；若相邻行框高度相差明显（标题紧跟正文），不要合并。
    if max(previous.bbox.h, current.bbox.h) > min(previous.bbox.h, current.bbox.h) * 1.28:
        return None
    overlap = _h_overlap_ratio(previous.bbox, current.bbox)
    left_delta = abs(previous.bbox.x0 - current.bbox.x0)
    if not (overlap >= 0.45 or left_delta <= h * 1.2):
        return None
    if should_merge_hyphenated(previous.text, current.text):
        return 0.95
    if _looks_like_paragraph_break(paragraph, previous, current, metrics, vertical_gap, overlap, left_delta):
        return None
    if _looks_like_grid_cell(previous, metrics) and _looks_like_grid_cell(current, metrics):
        return None
    if _looks_like_standalone_control(previous) or _looks_like_standalone_control(current):
        return None
    indent_delta = current.bbox.x0 - previous.bbox.x0
    if abs(indent_delta) > h * 2.5 and overlap < 0.7:
        return None
    left_affinity = 1 - min(1.0, left_delta / max(h * 1.2, 1.0))
    gap_affinity = 1 - min(1.0, vertical_gap / max(h * 1.25, 1.0))
    height_affinity = min(previous.bbox.h, current.bbox.h) / max(max(previous.bbox.h, current.bbox.h), 1.0)
    horizontal_affinity = max(overlap, left_affinity)
    confidence = horizontal_affinity * 0.45 + gap_affinity * 0.35 + height_affinity * 0.20
    return confidence if confidence >= 0.48 else None


def _detect_alignment(lines: list[LineSegment]) -> str:
    if len(lines) < 2:
        return "left"
    lefts = [ln.bbox.x0 for ln in lines]
    rights = [ln.bbox.x1 for ln in lines]
    centers = [ln.bbox.cx for ln in lines]
    maxw = max(ln.bbox.w for ln in lines)
    left_var = max(lefts) - min(lefts)
    right_var = max(rights) - min(rights)
    center_var = max(centers) - min(centers)
    if center_var <= maxw * 0.10 and center_var * 1.5 < min(left_var, right_var):
        return "center"
    if right_var * 1.5 < min(left_var, center_var):
        return "right"
    return "left"


def analyze_items(items: list[OcrItem]) -> list[TextBlock]:
    segments = build_line_segments(items)
    if not segments:
        return []
    line_h = max(1.0, _median([s.bbox.h for s in segments]))
    metrics = _Metrics(line_h, _estimate_normal_gap(segments, line_h))

    paragraphs: list[_Paragraph] = []
    for seg in sorted(segments, key=lambda s: (s.bbox.y0, s.bbox.x0)):
        best: _Paragraph | None = None
        best_score = float("-inf")
        for p in paragraphs:
            last = p.last
            if seg.bbox.y0 < last.bbox.y0:
                continue
            conf = _can_append(p, seg, metrics)
            if conf is None:
                continue
            overlap = _h_overlap_ratio(last.bbox, seg.bbox)
            left_score = 1 - min(1.0, abs(last.bbox.x0 - seg.bbox.x0) / max(metrics.h, 1.0))
            gap_score = 1 - min(1.0, _v_gap(last.bbox, seg.bbox) / max(metrics.h, 1.0))
            score = overlap * 3 + left_score + gap_score + conf
            if score > best_score:
                best, best_score = p, score
        if best is None:
            paragraphs.append(_Paragraph(seg))
        else:
            best.lines.append(seg)

    paragraphs.sort(key=lambda p: (min(l.bbox.y0 for l in p.lines), min(l.bbox.x0 for l in p.lines)))
    blocks: list[TextBlock] = []
    for idx, p in enumerate(paragraphs):
        bbox = union_bbox([l.bbox for l in p.lines])
        # 文字块高度取中位行高；用于估算字号
        block_line_h = max(1.0, _median([l.bbox.h for l in p.lines]))
        blocks.append(
            TextBlock(
                id=idx,
                text=join_line_texts([l.text for l in p.lines]),
                lines=list(p.lines),
                bbox=bbox,
                line_height=block_line_h,
                align=_detect_alignment(p.lines),
            )
        )
    return blocks


def has_translatable_chars(text: str) -> bool:
    return any(ch.isalpha() for ch in text)

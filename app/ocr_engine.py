"""RapidOCR 本地识别封装（多模型双引擎）。

RapidOCR 默认的 PP-OCRv6 small 识别模型覆盖中文、英文、日文和多种拉丁语系，
但**不包含西里尔字母**。俄语等西里尔文字若用默认模型，会得到大量乱码拉丁字符，
进而导致「漏译」和错误译文。这里并行准备两套本地识别引擎：

* default: PP-OCRv6 small —— 中文/日文/英文/拉丁语系；
* cyrillic: PP-OCRv5 mobile cyrillic rec —— 俄语、乌克兰语、保加利亚语等西里尔文，
  同时也能较好地识别拉丁字母与数字。

两套结果在行级别合并：西里尔文行替换默认模型的乱码；中文/日文页面则信任默认模型，
不让第二引擎的噪声覆盖正确的中日韩文字。全部模型随程序离线运行。
"""
from __future__ import annotations

import logging
import threading
from typing import Any

import numpy as np

log = logging.getLogger(__name__)

_ENGINE = None
_CYR_ENGINE = None
_LOCK = threading.Lock()


def get_engine():
    """默认 RapidOCR 引擎（中文/日文/英文/拉丁语系）。"""
    global _ENGINE
    if _ENGINE is None:
        from rapidocr import RapidOCR

        try:
            _ENGINE = RapidOCR(params={"Global.log_level": "error"})
        except Exception:
            _ENGINE = RapidOCR()
    return _ENGINE


def get_cyrillic_engine():
    """西里尔文识别引擎（PP-OCRv5 mobile + cyrillic rec 模型，随包内置）。"""
    global _CYR_ENGINE
    if _CYR_ENGINE is None:
        from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

        params = {
            "Global.log_level": "error",
            "Rec.lang_type": LangRec.CYRILLIC,
            "Rec.ocr_version": OCRVersion.PPOCRV5,
            "Rec.model_type": ModelType.MOBILE,
        }
        _CYR_ENGINE = RapidOCR(params=params)
    return _CYR_ENGINE


def _run_engine(engine, bgr: np.ndarray) -> tuple[list, list[str], list[float]]:
    result = engine(bgr)
    boxes = getattr(result, "boxes", None)
    txts = getattr(result, "txts", None)
    scores = getattr(result, "scores", None)
    if boxes is None or txts is None or scores is None or len(txts) == 0:
        return [], [], []
    boxes_list = boxes.tolist() if hasattr(boxes, "tolist") else list(boxes)
    return boxes_list, [str(t) for t in txts], [float(s) for s in scores]


# ---------------------------------------------------------------- merge helpers
def _is_cyrillic(ch: str) -> bool:
    o = ord(ch)
    return 0x0400 <= o <= 0x052F


def _is_cjk_like(ch: str) -> bool:
    o = ord(ch)
    return (
        0x3040 <= o <= 0x30FF      # kana
        or 0x3400 <= o <= 0x4DBF   # CJK ext A
        or 0x4E00 <= o <= 0x9FFF   # CJK unified
        or 0xAC00 <= o <= 0xD7AF   # Hangul
        or 0xF900 <= o <= 0xFAFF   # compatibility ideographs
        or 0x20000 <= o <= 0x2FA1F
    )


def _count_chars(texts: list[str], scores: list[float], predicate, min_score: float = 0.0) -> int:
    n = 0
    for t, s in zip(texts, scores):
        if s < min_score:
            continue
        n += sum(1 for ch in t if predicate(ch))
    return n


def _bbox(box) -> tuple[float, float, float, float]:
    xs = [float(p[0]) for p in box]
    ys = [float(p[1]) for p in box]
    return min(xs), min(ys), max(xs), max(ys)


def _overlap_min_ratio(a, b) -> float:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    iw = max(0.0, min(ax1, bx1) - max(ax0, bx0))
    ih = max(0.0, min(ay1, by1) - max(ay0, by0))
    inter = iw * ih
    area_a = max(1.0, (ax1 - ax0) * (ay1 - ay0))
    area_b = max(1.0, (bx1 - bx0) * (by1 - by0))
    return inter / min(area_a, area_b)


def _merge_ocr_results(d_boxes, d_texts, d_scores, c_boxes, c_texts, c_scores):
    """把西里尔模型的结果并进默认模型结果。

    - 只采纳西里尔模型里含 >=2 个西里尔字母、置信度 >=0.55 的行；
    - 与默认结果重叠的西里尔行替换掉默认行（默认模型无法识别西里尔文）；
    - 如果页面上默认模型已识别出成片的中/日/韩文字，则绝不以此覆盖那些 CJK 行；
    - 无西里尔文的页面上，第二引擎结果不会进入最终结果。
    """
    d_items = []
    for i, (box, text, score) in enumerate(zip(d_boxes, d_texts, d_scores)):
        d_items.append({
            "box": box, "text": str(text), "score": float(score),
            "bbox": _bbox(box), "removed": False, "from_cyr": False,
        })

    cjk_chars = _count_chars(d_texts, d_scores, _is_cjk_like, min_score=0.70)
    cjk_page = cjk_chars >= 4

    added = []
    for cbox, ctext, cscore in zip(c_boxes, c_texts, c_scores):
        ctext = str(ctext).strip()
        cscore = float(cscore)
        if not ctext:
            continue
        cyr_letters = sum(1 for ch in ctext if _is_cyrillic(ch))
        if cyr_letters < 2 or cscore < 0.55:
            continue
        cbb = _bbox(cbox)
        overlapping = []
        for d in d_items:
            if d["removed"]:
                continue
            if _overlap_min_ratio(cbb, d["bbox"]) >= 0.5:
                overlapping.append(d)
        if not overlapping:
            # 默认引擎完全漏掉的一段西里尔文。中文页面上保守一些，避免噪声。
            if cscore >= (0.85 if cjk_page else 0.60) and cyr_letters >= 2:
                added.append({"box": cbox, "text": ctext, "score": cscore, "bbox": cbb,
                              "removed": False, "from_cyr": True})
            continue
        if cjk_page and any(any(_is_cjk_like(ch) for ch in d["text"]) for d in overlapping):
            # 默认模型已在这块区域识别出中日韩文字——不拿第二引擎覆盖它
            continue
        for d in overlapping:
            d["removed"] = True
        added.append({"box": cbox, "text": ctext, "score": cscore, "bbox": cbb,
                      "removed": False, "from_cyr": True})

    merged = []
    for d in d_items:
        if not d["removed"]:
            merged.append(d)
    merged.extend(added)
    # 阅读顺序（布局分析内部会重新排序，这里只是稳定输出）
    merged.sort(key=lambda it: (it["bbox"][1], it["bbox"][0], it["text"]))
    return ([it["box"] for it in merged],
            [it["text"] for it in merged],
            [it["score"] for it in merged])


# ---------------------------------------------------------------- public API
def _should_run_cyrillic(texts: list[str], scores: list[float]) -> bool:
    """默认模型足够好时不必再跑第二引擎（省 ~1.5 秒）。

    - 中文/日文/韩文页面：CJK 字符占比高，默认 PP-OCRv6 已可用，跳过；
    - 干净英文/拉丁文页面：平均置信度通常 0.98+，跳过；
    - 俄文等西里尔页面：默认模型只能吐出低质量拉丁乱码，平均置信度下降，
      或大量行置信度偏低——此时启用西里尔识别引擎。
    """
    if not texts:
        return False
    total_letters = 0
    cjk = 0
    for t in texts:
        for ch in t:
            if ch.isalpha():
                total_letters += 1
                if _is_cjk_like(ch):
                    cjk += 1
    if total_letters > 0 and cjk / total_letters >= 0.12:
        return False
    avg = sum(scores) / max(1, len(scores))
    low_ratio = sum(1 for s in scores if s < 0.80) / max(1, len(scores))
    return not (avg >= 0.975 and low_ratio <= 0.02)


def detect_rgb(rgb: np.ndarray, force_cyrillic: bool | None = None) -> tuple[Any, list[str], list[float]]:
    """输入 HxWx3 uint8 RGB（可带裁剪），返回合并后的 (boxes, texts, scores)。"""
    bgr = np.ascontiguousarray(rgb[:, :, ::-1])
    d_boxes, d_texts, d_scores = _run_engine(get_engine(), bgr)
    if force_cyrillic is None:
        need_cyr = _should_run_cyrillic(d_texts, d_scores)
    else:
        need_cyr = bool(force_cyrillic)
    if not need_cyr:
        return d_boxes, d_texts, d_scores
    try:
        c_boxes, c_texts, c_scores = _run_engine(get_cyrillic_engine(), bgr)
    except Exception:  # noqa: BLE001 - 西里尔模型异常不应让整个识别失败
        log.exception("cyrillic OCR engine failed; using default engine only")
        return d_boxes, d_texts, d_scores
    if not c_texts:
        return d_boxes, d_texts, d_scores
    return _merge_ocr_results(d_boxes, d_texts, d_scores, c_boxes, c_texts, c_scores)


def warmup() -> None:
    try:
        get_engine()
        get_cyrillic_engine()
        dummy = np.full((40, 120, 3), 255, dtype=np.uint8)
        _run_engine(_ENGINE, dummy)
        _run_engine(_CYR_ENGINE, dummy)
        log.info("OCR engines warmed (default PP-OCRv6 + cyrillic PP-OCRv5)")
    except Exception as exc:  # noqa: BLE001
        log.exception("OCR warmup failed: %s", exc)

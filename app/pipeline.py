"""后台流水线：本地 OCR → 段落恢复 → 在线翻译 → 原位重绘。"""
from __future__ import annotations

import logging
import queue
import re
import threading
import time
import traceback
from dataclasses import dataclass

from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage

from .config import target_font_families
from .layout import analyze_items, has_translatable_chars, items_from_ocr
from .ocr_engine import detect_rgb, warmup as ocr_warmup
from .renderer import (
    compute_safe_extra,
    estimate_style,
    qimage_to_numpy,
    render_block,
)
from .translator import GoogleWebTranslator, same_language

log = logging.getLogger(__name__)


def _is_translatable_block(block) -> bool:
    """单字母（常见于 logo、图标、快捷键提示）不翻译；纯数字/符号也不翻译。"""
    text = block.text.strip()
    letters = sum(1 for ch in text if ch.isalpha())
    return letters >= 2


@dataclass
class ScreenJob:
    index: int
    image: QImage
    roi: tuple[int, int, int, int] | None = None


class PipelineWorker(QThread):
    progress = Signal(int, str, int, int)   # gen, phase, done, total
    image_ready = Signal(int, int, object)  # gen, screen index, QImage
    finished = Signal(int, object)          # gen, stats dict
    failed = Signal(int, str)               # gen, message

    def __init__(self):
        super().__init__()
        self._queue: "queue.Queue[tuple | None]" = queue.Queue()
        self._cancel: dict[int, threading.Event] = {}
        self._lock = threading.Lock()
        self._translator: GoogleWebTranslator | None = None

    def submit(self, gen: int, screens: list[ScreenJob], target: str, min_confidence: float,
               translate_complex_background: bool = False):
        ev = threading.Event()
        with self._lock:
            self._cancel[gen] = ev
        self._queue.put((gen, screens, target, min_confidence, translate_complex_background, ev))

    def cancel(self, gen: int | None = None):
        with self._lock:
            if gen is None:
                for ev in self._cancel.values():
                    ev.set()
            else:
                ev = self._cancel.get(gen)
                if ev is not None:
                    ev.set()

    def stop(self):
        self.cancel(None)
        self._queue.put(None)

    def _is_cancelled(self, ev: threading.Event) -> bool:
        return ev.is_set()

    # -------------------------------------------------------------- worker thread
    def run(self):  # noqa: D401
        log.info("pipeline thread started; warming up OCR")
        try:
            ocr_warmup()
        except Exception:  # noqa: BLE001
            log.exception("OCR warmup error")
        try:
            self._translator = GoogleWebTranslator()
            self._translator.warmup()
        except Exception:  # noqa: BLE001
            log.exception("translator init failed")
        while True:
            item = self._queue.get()
            if item is None:
                break
            gen, screens, target, min_conf, translate_complex, ev = item
            try:
                self._process(gen, screens, target, min_conf, translate_complex, ev)
            except Exception as exc:  # noqa: BLE001
                log.error("pipeline job %s failed: %s\n%s", gen, exc, traceback.format_exc())
                self.failed.emit(gen, f"处理失败：{exc}")
            finally:
                with self._lock:
                    self._cancel.pop(gen, None)
        log.info("pipeline thread stopped")

    def _process(self, gen: int, screens: list[ScreenJob], target: str, min_conf: float,
                 translate_complex: bool, ev: threading.Event):
        t0 = time.time()
        self.progress.emit(gen, "ocr", 0, len(screens))
        if self._translator is None:
            self._translator = GoogleWebTranslator()
        families = target_font_families(target)

        prepared = []
        composites: dict[int, QImage] = {}
        candidates: list[tuple[int, object, int, float]] = []  # screen_idx, block, safe_extra, ...
        total_blocks = 0
        for s in screens:
            if self._is_cancelled(ev):
                return
            qimg = s.image.convertToFormat(QImage.Format.Format_RGB888)
            # 关键：QScreen.grabWindow 得到的 QImage 带有 1.5 之类的 devicePixelRatio。
            # 工作线程里我们用真实物理像素坐标绘图；若保留 DPR，QPainter 会把坐标和字号
            # 再乘一次 DPR，文字和背景块就会放大错位。统一设为 1.0。
            qimg.setDevicePixelRatio(1.0)
            full = qimage_to_numpy(qimg)
            H, W = full.shape[:2]
            if s.roi is not None:
                rx, ry, rx1, ry1 = s.roi
                rx = max(0, min(W, int(rx)))
                ry = max(0, min(H, int(ry)))
                rx1 = max(rx, min(W, int(rx1)))
                ry1 = max(ry, min(H, int(ry1)))
                crop = full[ry:ry1, rx:rx1]
                offset = (rx, ry)
            else:
                crop = full
                offset = (0, 0)
            boxes, texts, scores = detect_rgb(crop)
            items = items_from_ocr(boxes, texts, scores, W, H, offset, min_conf)
            blocks = analyze_items(items)
            total_blocks += len(blocks)
            safe = compute_safe_extra(blocks, W, H)
            composites[s.index] = qimg.copy()
            prepared.append((s.index, full, blocks, safe))
            log.info("screen %s OCR: %d items -> %d blocks (%.2fs)", s.index, len(items), len(blocks), time.time() - t0)

        candidates = []
        skipped_complex = 0
        for screen_idx, full, blocks, safe in prepared:
            for b in blocks:
                if not _is_translatable_block(b):
                    continue
                style = estimate_style(full, b)
                # 照片、游戏封面、彩色艺术字上的文字背景通常不是纯色（uniform=False）。
                # 在这类纹理上做全框 inpaint 很容易留下涂抹/残影，比不翻更难看，所以默认
                # 保留原图不动；确有需要可在 config.json 打开 translate_image_text。
                if (not style.uniform) and (not translate_complex):
                    skipped_complex += 1
                    continue
                # 复用样式估计，避免绘制时再算一次
                try:
                    b._style = style
                except Exception:
                    pass
                candidates.append((screen_idx, b, safe.get(b.id, 0)))

        stats = {
            "elapsed": 0.0,
            "blocks_total": total_blocks,
            "candidates": len(candidates),
            "translated": 0,
            "drawn": 0,
            "skipped_same_lang": 0,
            "skipped_complex": skipped_complex,
            "failed": 0,
            "errors": [],
            "message": "",
        }

        if not candidates:
            stats["elapsed"] = time.time() - t0
            if skipped_complex > 0:
                stats["message"] = "界面文字已处理；图片/封面上的艺术字默认保留"
            else:
                stats["message"] = "没有识别到可翻译的文字"
            self.finished.emit(gen, stats)
            return

        self.progress.emit(gen, "translate", 0, len(candidates))
        texts = [b.text for _, b, _ in candidates]
        results = self._translator.translate_texts(texts, target)
        if self._is_cancelled(ev):
            return

        by_screen_drawn: dict[int, int] = {}
        done = 0
        error_msgs: list[str] = []
        for (screen_idx, block, safe_extra), res in zip(candidates, results):
            if self._is_cancelled(ev):
                return
            done += 1
            if res.error:
                stats["failed"] += 1
                if res.error not in error_msgs:
                    error_msgs.append(res.error)
            elif res.text is None or not res.text.strip():
                stats["failed"] += 1
            elif (
                same_language(res.detected, target)
                or re.sub(r"\s+", "", res.text) == re.sub(r"\s+", "", block.text)
            ):
                # 已是目标语言，或翻译服务原样返回（如专有名词）——保留原画面不动
                stats["skipped_same_lang"] += 1
            else:
                ctx = next((p for p in prepared if p[0] == screen_idx), None)
                if ctx is None:
                    stats["failed"] += 1
                    continue
                ok = render_block(composites[screen_idx], ctx[1], block, res.text, families, safe_extra)
                if ok:
                    stats["translated"] += 1
                    stats["drawn"] += 1
                    by_screen_drawn[screen_idx] = by_screen_drawn.get(screen_idx, 0) + 1
                else:
                    stats["failed"] += 1
            if done % 4 == 0 or done == len(candidates):
                self.progress.emit(gen, "translate", done, len(candidates))

        for screen_idx, count in by_screen_drawn.items():
            if count > 0:
                self.image_ready.emit(gen, screen_idx, composites[screen_idx].copy())

        stats["errors"] = error_msgs[:3]
        stats["elapsed"] = time.time() - t0
        if stats["drawn"] > 0:
            stats["message"] = f"已原位替换 {stats['drawn']} 处文字"
            if stats["failed"]:
                stats["message"] += f" · {stats['failed']} 处未翻译"
        elif stats["failed"] > 0 and stats["translated"] == 0:
            stats["message"] = "翻译暂时不可用，原画面保持不变"
        else:
            stats["message"] = "画面里没有需要翻译的外文"
        log.info("job %s finished: %s", gen, stats)
        self.finished.emit(gen, stats)

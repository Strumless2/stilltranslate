"""应用控制器：热键、截屏、覆盖层、流水线之间的编排。"""
from __future__ import annotations

import logging
import time

from PySide6.QtCore import QObject, QPoint, QRect, Signal
from PySide6.QtGui import QCursor, QGuiApplication, QImage
from PySide6.QtWidgets import QApplication

from .overlay import FrozenOverlay, RegionSelectOverlay
from .pipeline import PipelineWorker, ScreenJob

log = logging.getLogger(__name__)

ID_FULLSCREEN = 1
ID_REGION = 2
ID_ESCAPE = 3


class AppController(QObject):
    state_changed = Signal(str)

    def __init__(self, app: QApplication, cfg: dict, hotkeys, show_main):
        super().__init__()
        self.app = app
        self.cfg = cfg
        self.hotkeys = hotkeys
        self._show_main = show_main
        self._hide_main = lambda: None
        self._worker = PipelineWorker()
        self._worker.progress.connect(self._on_progress)
        self._worker.image_ready.connect(self._on_image_ready)
        self._worker.finished.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

        self._gen = 0
        self._active = False
        self._mode: str | None = None  # select / frozen
        self._overlays: dict[int, FrozenOverlay] = {}
        self._select_overlays: list[RegionSelectOverlay] = []
        self._captured: list[tuple[object, QImage]] = []
        self._hud_index: int | None = None
        self._restore_main = False
        self._escape_on = False

        self.hotkeys.triggered.connect(self._on_hotkey)
        self.register_hotkeys()

    # ---------------------------------------------------------- hotkeys
    def register_hotkeys(self) -> dict[str, bool]:
        result = {}
        result["fullscreen"] = self.hotkeys.register(ID_FULLSCREEN, "fullscreen", self.cfg["hotkey_fullscreen"])
        result["region"] = self.hotkeys.register(ID_REGION, "region", self.cfg["hotkey_region"])
        self.hotkey_ok = result
        return result

    def _set_escape(self, on: bool):
        if on and not self._escape_on:
            ok = self.hotkeys.register(ID_ESCAPE, "escape", "Esc")
            self._escape_on = bool(ok)
            if not ok:
                log.warning("global Esc registration failed; widget key handling remains")
        elif not on and self._escape_on:
            self.hotkeys.unregister(ID_ESCAPE)
            self._escape_on = False

    def _on_hotkey(self, name: str):
        log.info("hotkey signal: %s (mode=%s active=%s)", name, self._mode, self._active)
        if name == "escape":
            if self._mode == "select":
                self.cancel_region()
            elif self._active:
                self.close_overlay()
            return
        if name == "fullscreen":
            if self._mode == "select":
                self.cancel_region()
                return
            if self._active:
                self.close_overlay()
                return
            self.start_fullscreen()
        elif name == "region":
            if self._mode == "select":
                return
            if self._active:
                return
            self.start_region()

    def _window_visible(self) -> bool:
        # show_main 返回 bool 不方便，由 main 设置属性
        return bool(getattr(self, "main_window_visible", lambda: False)())

    # ---------------------------------------------------------- capture
    @staticmethod
    def _capture_screens() -> list[tuple[object, QImage]]:
        captured: list[tuple[object, QImage]] = []
        for screen in QGuiApplication.screens():
            try:
                pm = screen.grabWindow(0)
                if pm.isNull():
                    continue
                img = pm.toImage().convertToFormat(QImage.Format.Format_RGB888)
                if img.isNull():
                    continue
                captured.append((screen, img))
            except Exception:  # noqa: BLE001
                log.exception("grabWindow failed for screen %s", getattr(screen, "name", lambda: "?"))
        return captured

    def _hud_screen_index(self, captured, screens):
        cursor = QCursor.pos()
        for i, (screen, _img) in enumerate(captured):
            try:
                if screen.geometry().contains(cursor):
                    return i
            except Exception:
                pass
        # fallback: first screen
        return 0 if captured else None

    def _make_hud_loading(self):
        if self._hud_index is not None and self._hud_index in self._overlays:
            self._overlays[self._hud_index].set_hud("loading", "正在识别屏幕文字…")

    # ---------------------------------------------------------- start fullscreen
    def _hide_main_if_visible(self):
        if self._window_visible():
            try:
                self._hide_main()
            except Exception:
                pass
            return True
        return False

    def start_fullscreen(self, restore_main: bool = False):
        if self._active or self._mode:
            return
        if self._hide_main_if_visible():
            restore_main = True
        # 给窗口系统一点时间完成隐藏动画/重绘，避免把主界面截进冻结画面
        QApplication.processEvents()
        started = time.time()
        captured = self._capture_screens()
        if not captured:
            log.error("no screens could be captured")
            return
        self._restore_main = restore_main
        self._gen += 1
        self._active = True
        self._mode = "frozen"
        self._captured = captured
        self._hud_index = self._hud_screen_index(captured, QGuiApplication.screens())
        self._overlays = {}
        for i, (screen, img) in enumerate(captured):
            ov = FrozenOverlay(screen, img, show_hud=(i == self._hud_index))
            ov.close_requested.connect(self.close_overlay)
            self._overlays[i] = ov
        # 先显示全部遮罩，再启动翻译
        for ov in self._overlays.values():
            ov.start()
        self._make_hud_loading()
        self._set_escape(True)
        self._worker.submit(
            self._gen,
            [ScreenJob(i, img, None) for i, (_screen, img) in enumerate(captured)],
            self.cfg["target_language"],
            float(self.cfg.get("min_confidence", 0.55)),
            bool(self.cfg.get("translate_image_text", False)),
        )
        log.info("start fullscreen translate gen=%s screens=%d capture+show=%.3fs", self._gen, len(captured), time.time() - started)
        self.state_changed.emit("loading")

    # ---------------------------------------------------------- region selection
    def start_region(self, restore_main: bool = False):
        if self._active or self._mode:
            return
        if self._hide_main_if_visible():
            restore_main = True
        QApplication.processEvents()
        captured = self._capture_screens()
        if not captured:
            log.error("no screens could be captured")
            return
        self._restore_main = restore_main
        self._gen += 1
        self._active = True
        self._mode = "select"
        self._captured = captured
        self._overlays = {}
        self._hud_index = None
        self._select_overlays = []
        for screen, img in captured:
            so = RegionSelectOverlay(screen, img)
            so.selected.connect(self._on_region_selected)
            so.cancelled.connect(self.cancel_region)
            self._select_overlays.append(so)
        for so in self._select_overlays:
            so.start()
        self._set_escape(True)
        log.info("region selection started gen=%s screens=%d", self._gen, len(captured))
        self.state_changed.emit("selecting")

    def cancel_region(self):
        if self._mode != "select":
            return
        self._close_selection_overlays()
        self._active = False
        self._mode = None
        self._set_escape(False)
        self._after_close()

    def _close_selection_overlays(self):
        for so in self._select_overlays:
            try:
                so.hide()
            except Exception:
                pass
        for so in self._select_overlays:
            try:
                so.deleteLater()
            except Exception:
                pass
        self._select_overlays = []

    def _close_frozen_overlays(self):
        for ov in list(self._overlays.values()):
            try:
                ov.hide()
            except Exception:
                pass
        for ov in list(self._overlays.values()):
            try:
                ov.deleteLater()
            except Exception:
                pass
        self._overlays = {}
        self._hud_index = None

    def _on_region_selected(self, overlay, rect: QRect):
        if self._mode != "select":
            return
        idx = None
        for i, so in enumerate(self._select_overlays):
            if so is overlay:
                idx = i
                break
        if idx is None or idx >= len(self._captured):
            self.cancel_region()
            return
        screen, img = self._captured[idx]
        self._close_selection_overlays()
        self._mode = "frozen"
        self._hud_index = idx
        ov = FrozenOverlay(screen, img, show_hud=True)
        ov.close_requested.connect(self.close_overlay)
        self._overlays = {idx: ov}
        ov.start()
        self._make_hud_loading()
        geo = screen.geometry()
        sx = img.width() / max(1, geo.width())
        sy = img.height() / max(1, geo.height())
        x0 = int(round(rect.x() * sx))
        y0 = int(round(rect.y() * sy))
        x1 = int(round((rect.x() + rect.width()) * sx))
        y1 = int(round((rect.y() + rect.height()) * sy))
        x0 = max(0, min(img.width() - 1, x0))
        y0 = max(0, min(img.height() - 1, y0))
        x1 = max(x0 + 1, min(img.width(), x1))
        y1 = max(y0 + 1, min(img.height(), y1))
        self._worker.submit(
            self._gen,
            [ScreenJob(idx, img, (x0, y0, x1, y1))],
            self.cfg["target_language"],
            float(self.cfg.get("min_confidence", 0.55)),
            bool(self.cfg.get("translate_image_text", False)),
        )
        self.state_changed.emit("loading")
        log.info("region selected gen=%s screen=%s roi=%s", self._gen, idx, (x0, y0, x1, y1))

    # ---------------------------------------------------------- worker signals
    def _on_progress(self, gen: int, phase: str, done: int, total: int):
        if gen != self._gen or not self._active:
            return
        hud = self._overlays.get(self._hud_index) if self._hud_index is not None else None
        if hud is None:
            return
        if phase == "ocr":
            hud.update_hud_text("正在识别屏幕文字…")
        elif phase == "translate":
            if done <= 0:
                hud.update_hud_text(f"正在翻译文字 · {total} 段…" if total else "正在翻译文字…")
            else:
                hud.update_hud_text(f"正在原位排版 · {done}/{total}")

    def _on_image_ready(self, gen: int, screen_index: int, image):
        if gen != self._gen or not self._active:
            return
        ov = self._overlays.get(screen_index)
        if ov is not None and image is not None:
            ov.set_image(image)

    def _on_finished(self, gen: int, stats: dict):
        if gen != self._gen or not self._active:
            return
        hud = self._overlays.get(self._hud_index) if self._hud_index is not None else None
        drawn = int(stats.get("drawn", 0))
        failed = int(stats.get("failed", 0))
        msg = str(stats.get("message", ""))
        if drawn > 0:
            if hud is not None:
                hud.set_hud("done", f"{msg} · Esc 或右键恢复原画面")
        elif failed > 0:
            if hud is not None:
                hud.set_hud("error", f"{msg} · Esc 或右键恢复原画面")
        else:
            if hud is not None:
                hud.set_hud("empty", f"{msg} · Esc 或右键恢复原画面")
        self.state_changed.emit("done")
        log.info("displayed translation gen=%s stats=%s", gen, stats)

    def _on_failed(self, gen: int, message: str):
        if gen != self._gen or not self._active:
            return
        hud = self._overlays.get(self._hud_index) if self._hud_index is not None else None
        if hud is not None:
            hud.set_hud("error", f"{message} · Esc 或右键恢复原画面")
        self.state_changed.emit("error")

    # ---------------------------------------------------------- stop / cleanup
    def close_overlay(self):
        if not self._active and not self._overlays and not self._select_overlays:
            return
        self._worker.cancel(self._gen)
        self._close_selection_overlays()
        self._close_frozen_overlays()
        self._set_escape(False)
        self._active = False
        self._mode = None
        self._gen += 1  # 使还在路上的 worker 信号失效
        self._captured = []
        self.state_changed.emit("idle")
        log.info("overlay closed / original screen restored")
        self._after_close()

    def _after_close(self):
        if self._restore_main:
            self._restore_main = False
            try:
                self._show_main()
            except Exception:
                pass

    def shutdown(self):
        try:
            self._worker.cancel(None)
            self._worker.stop()
            self._worker.wait(3000)
        except Exception:
            pass
        try:
            self._close_selection_overlays()
            self._close_frozen_overlays()
            self.hotkeys.unregister_all()
        except Exception:
            pass

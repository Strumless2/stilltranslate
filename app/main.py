"""StillTranslate 入口。"""
from __future__ import annotations

import ctypes
import logging
import os
import sys
import time
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

from . import config
from .controller import AppController
from .hotkeys import HotkeyManager
from .window import MainWindow

log = logging.getLogger("stilltranslate")

SERVER_NAME = "StillTranslate_SingleInstance_v1"


def _setup_logging():
    config.log_dir()
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        handler = RotatingFileHandler(
            config.log_dir() / "stilltranslate.log", maxBytes=1_500_000, backupCount=2, encoding="utf-8"
        )
        handler.setFormatter(fmt)
        root.addHandler(handler)
    except Exception:
        pass
    if not config.is_frozen():
        stream = logging.StreamHandler(sys.stderr)
        stream.setFormatter(fmt)
        root.addHandler(stream)


def _set_app_user_model_id():
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(config.APP_ID)
    except Exception:
        pass


def _make_tray_icon(app: QApplication, window: MainWindow, controller: AppController, cfg: dict) -> QSystemTrayIcon | None:
    if not QSystemTrayIcon.isSystemTrayAvailable():
        log.warning("system tray not available")
        return None
    icon_path = config.resource_dir() / "assets" / "icon.ico"
    icon = QIcon(str(icon_path))
    if icon.isNull():
        icon = QIcon(str(config.resource_dir() / "assets" / "icon.png"))
    tray = QSystemTrayIcon(icon, app)
    tray.setToolTip(
        f"{config.APP_NAME} · {cfg['hotkey_fullscreen']} 整屏翻译 · {cfg['hotkey_region']} 框选翻译"
    )
    menu = QMenu()
    act_show = menu.addAction("打开 StillTranslate")
    act_show.triggered.connect(window.show_main)
    menu.addSeparator()
    act_full = menu.addAction(f"整屏冻结翻译    {cfg['hotkey_fullscreen']}")
    act_full.triggered.connect(lambda: controller.start_fullscreen(restore_main=False))
    act_region = menu.addAction(f"框选区域翻译    {cfg['hotkey_region']}")
    act_region.triggered.connect(lambda: controller.start_region(restore_main=False))
    menu.addSeparator()
    act_quit = menu.addAction("退出 StillTranslate")

    def on_tray_activated(reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            window.show_main()

    tray.activated.connect(on_tray_activated)
    # 保留菜单引用，避免被垃圾回收
    tray._menu = menu  # type: ignore[attr-defined]

    def quit_app():
        log.info("quit requested from tray")
        try:
            tray.hide()
        except Exception:
            pass
        window.allow_close = True
        try:
            controller.shutdown()
        except Exception:
            log.exception("shutdown error")
        try:
            if controller._server is not None:  # type: ignore[attr-defined]
                controller._server.close()
        except Exception:
            pass
        app.quit()

    act_quit.triggered.connect(quit_app)
    tray._quit_app = quit_app  # type: ignore[attr-defined]
    tray.setContextMenu(menu)
    tray.show()
    return tray


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    _setup_logging()
    _set_app_user_model_id()
    app = QApplication(argv)
    app.setApplicationName(config.APP_EN)
    app.setApplicationDisplayName(config.APP_NAME)
    app.setOrganizationName(config.APP_EN)
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(QIcon(str(config.resource_dir() / "assets" / "icon.png")))

    cfg = config.load_config()
    # 首次运行即落盘默认配置，方便用户直接编辑 data/config.json（语言、热键等）
    try:
        if not config.config_path().exists():
            config.save_config(cfg)
    except Exception:
        pass

    # ---- single instance: 第二次启动时唤起已有窗口
    probe = QLocalSocket()
    probe.connectToServer(SERVER_NAME)
    if probe.waitForConnected(250):
        probe.write(b"show")
        probe.flush()
        probe.waitForBytesWritten(300)
        probe.disconnectFromServer()
        return 0

    def excepthook(exc_type, exc, tb):
        log.error("unhandled exception:\n%s", "".join(traceback.format_exception(exc_type, exc, tb)))

    sys.excepthook = excepthook

    window_holder = {"window": None}
    controller_holder = {"controller": None}

    def show_main():
        w = window_holder["window"]
        if w is not None:
            w.show_main()

    sink = QWidget()
    sink.setWindowTitle("StillTranslateHotkeySink")
    sink.setWindowFlags(Qt.WindowType.Tool)
    sink.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    sink.resize(1, 1)
    hwnd = int(sink.winId())
    log.info("hotkey sink hwnd=%s", hwnd)
    hotkeys = HotkeyManager(hwnd)
    controller = AppController(app, cfg, hotkeys, show_main)
    controller.main_window_visible = lambda: bool(window_holder["window"] is not None and window_holder["window"].isVisible())
    controller_holder["controller"] = controller
    window = MainWindow(controller, cfg)
    window_holder["window"] = window
    controller._hide_main = window.hide

    tray = _make_tray_icon(app, window, controller, cfg)

    # ---- local server for second-instance activation
    server = QLocalServer()
    QLocalServer.removeServer(SERVER_NAME)
    try:
        server.listen(SERVER_NAME)
    except Exception:
        log.exception("local server listen failed")
    controller._server = server  # type: ignore[attr-defined]

    def on_new_connection():
        sock = server.nextPendingConnection()
        if sock is None:
            return
        command = "show"
        try:
            sock.waitForReadyRead(120)
            raw = bytes(sock.readAll()).decode("utf-8", "ignore").strip()
            if raw:
                command = raw.splitlines()[0].strip().lower()
        except Exception:
            pass
        try:
            sock.disconnectFromServer()
        except Exception:
            pass
        if command == "fullscreen":
            controller.start_fullscreen()
        elif command == "region":
            controller.start_region()
        elif command in ("escape", "close"):
            if controller._mode == "select":
                controller.cancel_region()
            else:
                controller.close_overlay()
        elif command == "quit":
            if getattr(tray, "_quit_app", None) is not None:
                tray._quit_app()
        elif command == "show":
            window.show_main()

    server.newConnection.connect(on_new_connection)

    if "--hidden" in argv:
        # 静默启动到托盘（用于测试或开机自启）
        log.info("started hidden in system tray")
    else:
        window.show_main()
    log.info("app started; version=%s; hotkeys=%s; target=%s", config.VERSION, controller.hotkey_ok, cfg["target_language"])

    # 首次启动的托盘提示
    def first_hint():
        if tray is not None and tray.isVisible():
            try:
                tray.showMessage(
                    "StillTranslate 已就绪",
                    f"按 {cfg['hotkey_fullscreen']} 整屏冻结翻译，按 {cfg['hotkey_region']} 框选翻译。\n翻译结果画面上按 Esc 或右键恢复原画面。",
                    QSystemTrayIcon.MessageIcon.Information,
                    5000,
                )
            except Exception:
                pass

    QTimer.singleShot(900, first_hint)

    def cleanup():
        try:
            controller.shutdown()
        except Exception:
            pass
        try:
            server.close()
        except Exception:
            pass

    app.aboutToQuit.connect(cleanup)
    code = app.exec()
    return int(code)


if __name__ == "__main__":
    raise SystemExit(main())

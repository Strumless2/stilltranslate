"""Win32 全局热键（RegisterHotKey + Qt 原生事件过滤）。"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal

_user32 = ctypes.WinDLL("user32", use_last_error=True)

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312

_user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
_user32.RegisterHotKey.restype = wintypes.BOOL
_user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.UnregisterHotKey.restype = wintypes.BOOL


class _MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", wintypes.POINT),
    ]


def parse_hotkey(spec: str) -> tuple[int, int] | None:
    parts = [p.strip() for p in spec.replace(" ", "").split("+") if p.strip()]
    if len(parts) < 1:
        return None
    mods = 0
    key = parts[-1]
    for p in parts[:-1]:
        q = p.lower()
        if q in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif q == "alt":
            mods |= MOD_ALT
        elif q == "shift":
            mods |= MOD_SHIFT
        elif q in ("win", "meta", "super"):
            mods |= MOD_WIN
        else:
            return None
    ku = key.upper()
    if len(ku) == 1 and (ku.isalnum()):
        vk = ord(ku)
    elif ku.startswith("F") and ku[1:].isdigit() and 1 <= int(ku[1:]) <= 24:
        vk = 0x70 + int(ku[1:]) - 1
    else:
        names = {
            "SPACE": 0x20, "TAB": 0x09, "ENTER": 0x0D, "ESC": 0x1B, "ESCAPE": 0x1B,
            "BACKSPACE": 0x08, "PRINTSCREEN": 0x2C, "INSERT": 0x2D, "DELETE": 0x2E,
            "HOME": 0x24, "END": 0x23, "PAGEUP": 0x21, "PAGEDOWN": 0x22,
            "UP": 0x26, "DOWN": 0x28, "LEFT": 0x25, "RIGHT": 0x27,
        }
        vk = names.get(ku)
        if vk is None:
            return None
    return mods, vk


class _NativeFilter(QAbstractNativeEventFilter):
    def __init__(self, callback):
        super().__init__()
        self._callback = callback
        self._last_key: tuple | None = None

    def nativeEventFilter(self, eventType, message):  # noqa: N802
        try:
            # Qt / PySide 对同一条原生消息可能回调两次（generic + dispatcher，或
            # nativeEventFilter 重入）。按消息内容+时间戳去重，否则一次热键会立刻
            # 触发两次（开→关）。
            msg = _MSG.from_address(int(message))
            if msg.message != WM_HOTKEY:
                return False, 0
            key = (int(msg.hwnd or 0), int(msg.wParam), int(msg.lParam), int(msg.time))
            if key == self._last_key:
                return False, 0
            self._last_key = key
            self._callback(int(msg.wParam))
        except Exception:
            pass
        return False, 0


class HotkeyManager(QObject):
    triggered = Signal(str)  # hotkey name

    def __init__(self, hwnd: int):
        super().__init__()
        self.hwnd = int(hwnd)
        self._id_to_name: dict[int, str] = {}
        self._registered: set[int] = set()
        self._filter = _NativeFilter(self._on_hotkey)
        from PySide6.QtCore import QCoreApplication

        QCoreApplication.instance().installNativeEventFilter(self._filter)

    def register(self, hotkey_id: int, name: str, spec: str) -> bool:
        parsed = parse_hotkey(spec)
        if parsed is None:
            return False
        mods, vk = parsed
        ok = bool(_user32.RegisterHotKey(self.hwnd, hotkey_id, mods | MOD_NOREPEAT, vk))
        if ok:
            self._id_to_name[hotkey_id] = name
            self._registered.add(hotkey_id)
        return ok

    def unregister(self, hotkey_id: int) -> None:
        if hotkey_id in self._registered:
            _user32.UnregisterHotKey(self.hwnd, hotkey_id)
            self._registered.discard(hotkey_id)
            self._id_to_name.pop(hotkey_id, None)

    def unregister_all(self) -> None:
        for hid in list(self._registered):
            self.unregister(hid)

    def _on_hotkey(self, hotkey_id: int) -> None:
        name = self._id_to_name.get(hotkey_id)
        if name is not None:
            self.triggered.emit(name)

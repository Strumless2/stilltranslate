"""应用配置与路径。"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

APP_NAME = "StillTranslate"
APP_EN = "StillTranslate"
APP_ID = "StillTranslate.Desktop"
VERSION = "1.1.0"

DEFAULT_CONFIG = {
    "target_language": "zh-CN",
    "hotkey_fullscreen": "Ctrl+Alt+Z",
    "hotkey_region": "Ctrl+Alt+X",
    "min_confidence": 0.55,
    "engine": "google_free",
    # 默认不翻译照片/封面艺术字：复杂纹理上擦除与重排容易产生残影，保留原图更自然
    "translate_image_text": False,
}

# (Google 语言代码, 中文名称, 本地文字名称)
TARGET_LANGUAGES = [
    ("zh-CN", "简体中文", "简体中文"),
    ("zh-TW", "繁體中文", "繁體中文"),
    ("en", "英语", "English"),
    ("ja", "日语", "日本語"),
    ("ko", "韩语", "한국어"),
    ("fr", "法语", "Français"),
    ("de", "德语", "Deutsch"),
    ("es", "西班牙语", "Español"),
    ("ru", "俄语", "Русский"),
    ("pt", "葡萄牙语", "Português"),
    ("it", "意大利语", "Italiano"),
]
LANG_LABEL = {code: label for code, label, _ in TARGET_LANGUAGES}
LANG_NATIVE = {code: native for code, _, native in TARGET_LANGUAGES}


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_dir() -> Path:
    """打包后资源在 _MEIPASS，开发时在项目根。"""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base)
    return Path(__file__).resolve().parent.parent


_DATA_DIR: Path | None = None


def _is_writable_dir(p: Path) -> bool:
    try:
        p.mkdir(parents=True, exist_ok=True)
        probe = p / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except Exception:
        return False


def app_data_dir() -> Path:
    """配置/日志目录：优先应用自身目录（便于便携使用），否则回退用户目录。

    某些受限运行环境下 Python 进程不能写 AppData；做成多候选使程序始终可启动。
    """
    global _DATA_DIR
    if _DATA_DIR is not None:
        return _DATA_DIR
    override = os.environ.get("INSCREEN_HOME")
    candidates: list[Path] = []
    if override:
        candidates.append(Path(override))
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "data")
    else:
        candidates.append(resource_dir() / "data")
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        candidates.append(Path(local) / "StillTranslate")
        candidates.append(Path.home() / "Documents" / "StillTranslate")
    candidates.append(Path(tempfile.gettempdir()) / "StillTranslate")
    for p in candidates:
        if _is_writable_dir(p):
            _DATA_DIR = p
            return p
    # 最后兜底：当前工作目录
    p = Path.cwd() / "StillTranslate"
    p.mkdir(parents=True, exist_ok=True)
    _DATA_DIR = p
    return p


def config_path() -> Path:
    return app_data_dir() / "config.json"


def log_dir() -> Path:
    p = app_data_dir() / "logs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    path = config_path()
    try:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                cfg.update({k: v for k, v in data.items() if k in DEFAULT_CONFIG})
    except Exception:
        pass
    if cfg.get("target_language") not in LANG_LABEL:
        cfg["target_language"] = DEFAULT_CONFIG["target_language"]
    return cfg


def save_config(cfg: dict) -> None:
    data = {k: cfg.get(k, v) for k, v in DEFAULT_CONFIG.items()}
    try:
        config_path().write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception:
        pass


def target_font_families(target: str) -> list[str]:
    if target == "zh-CN":
        primary = ["Microsoft YaHei UI", "Microsoft YaHei", "Noto Sans SC", "DengXian"]
    elif target == "zh-TW":
        primary = ["Microsoft JhengHei UI", "Microsoft JhengHei", "Noto Sans TC", "Microsoft YaHei UI"]
    elif target == "ja":
        primary = ["Yu Gothic UI", "Yu Gothic", "Meiryo", "Noto Sans JP"]
    elif target == "ko":
        primary = ["Malgun Gothic", "Noto Sans KR"]
    else:
        primary = ["Segoe UI Variable Text", "Segoe UI", "Arial"]
    fallback = ["Segoe UI", "Microsoft YaHei UI", "Malgun Gothic", "Yu Gothic UI", "Arial"]
    out = []
    for f in primary + fallback:
        if f not in out:
            out.append(f)
    return out

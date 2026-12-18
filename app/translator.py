"""在线文字翻译：Google 翻译免费网页端点（只发送 OCR 后的文字，不发送截图）。

思路参考 STranslate 的图片翻译链路：将多个文字块合批请求，减少延迟。
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass

import requests

log = logging.getLogger(__name__)

_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


@dataclass
class TranslationResult:
    text: str | None
    detected: str | None = None
    error: str | None = None


def _norm_lang(lang: str | None) -> str:
    if not lang:
        return ""
    s = lang.strip().lower().replace("_", "-")
    if s in ("zh", "zh-cn", "zh-hans", "zh-hans-cn", "zh-sg"):
        return "zh-cn"
    if s in ("zh-tw", "zh-hant", "zh-hk", "zh-hant-tw", "zh-hant-hk"):
        return "zh-tw"
    return s.split("-")[0] if s not in ("zh-cn", "zh-tw") else s


def same_language(detected: str | None, target: str) -> bool:
    """判断识别到的源语言是否已经是目标语言（此时不需要替换）。"""
    d = _norm_lang(detected)
    t = _norm_lang(target)
    if not d:
        return False
    if t in ("zh-cn", "zh-tw"):
        return d == t
    return d == t


def count_letters(text: str) -> int:
    return sum(1 for ch in text if ch.isalpha())


_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def clean_source_text(text: str) -> str:
    text = _CTRL_RE.sub(" ", text or "")
    return re.sub(r"\s+", " ", text).strip()


class GoogleWebTranslator:
    """批量调用 translate_a/t；带内存缓存、重试和逐条降级。"""

    def __init__(self, timeout: float = 15.0):
        self.timeout = timeout
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": _UA, "Accept": "*/*"})
        self._adapter = requests.adapters.HTTPAdapter(pool_connections=4, pool_maxsize=4)
        self._session.mount("https://", self._adapter)
        self._cache: "OrderedDict[tuple[str, str], TranslationResult]" = OrderedDict()
        self._cache_lock = threading.Lock()
        self._max_cache = 2048

    # ---------- cache ----------
    def _cache_get(self, target: str, src: str) -> TranslationResult | None:
        key = (target, src)
        with self._cache_lock:
            val = self._cache.get(key)
            if val is not None:
                self._cache.move_to_end(key)
                return TranslationResult(val.text, val.detected, None)
        return None

    def _cache_put(self, target: str, src: str, res: TranslationResult) -> None:
        if not res.text:
            return
        key = (target, src)
        with self._cache_lock:
            self._cache[key] = TranslationResult(res.text, res.detected)
            self._cache.move_to_end(key)
            while len(self._cache) > self._max_cache:
                self._cache.popitem(last=False)

    # ---------- raw HTTP ----------
    def _post_batch(self, texts: list[str], target: str) -> list[tuple[str, str]]:
        url = "https://translate.googleapis.com/translate_a/t"
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                resp = self._session.post(
                    url,
                    params={"client": "gtx", "sl": "auto", "tl": target},
                    data=[("q", t) for t in texts],
                    timeout=(6.0, max(16.0, self.timeout)),
                )
                if resp.status_code == 429 or resp.status_code >= 500:
                    raise requests.HTTPError(f"HTTP {resp.status_code}")
                resp.raise_for_status()
                data = json.loads(resp.text)
                # 正常返回: [[译文, 检测语言], ...]；单条时有的版本返回 [译文, 检测语言]
                if data and isinstance(data[0], str):
                    data = [data]
                out: list[tuple[str, str]] = []
                for item in data:
                    if isinstance(item, list) and len(item) >= 2 and isinstance(item[0], str):
                        out.append((item[0], str(item[1])))
                    elif isinstance(item, str):
                        out.append((item, ""))
                    else:
                        raise ValueError("unexpected translation payload")
                if len(out) != len(texts):
                    raise ValueError(f"translation count mismatch {len(out)} != {len(texts)}")
                return out
            except Exception as exc:  # noqa: BLE001 - 需要网络重试
                last_exc = exc
                log.warning("translate batch failed (attempt %s): %s", attempt + 1, exc)
                if attempt < 2:
                    time.sleep(0.7 * (attempt + 1))
        raise RuntimeError(str(last_exc) if last_exc else "translation failed")

    def _post_single_fallback(self, text: str, target: str) -> tuple[str, str]:
        url = "https://translate.googleapis.com/translate_a/single"
        last_exc: Exception | None = None
        for attempt in range(2):
            try:
                resp = self._session.get(
                    url,
                    params={
                        "client": "gtx",
                        "sl": "auto",
                        "tl": target,
                        "dt": "t",
                        "q": text,
                    },
                    timeout=(6.0, max(16.0, self.timeout)),
                )
                resp.raise_for_status()
                data = json.loads(resp.text)
                translated = "".join(seg[0] for seg in data[0] if seg and seg[0])
                detected = ""
                if len(data) > 2 and isinstance(data[2], str):
                    detected = data[2]
                return translated, detected
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                if attempt == 0:
                    time.sleep(0.6)
        raise RuntimeError(str(last_exc) if last_exc else "translation failed")

    # ---------- chunking ----------
    @staticmethod
    def _split_long(text: str, limit: int = 1000) -> list[str]:
        """把超长单块按句子切分；正常屏幕段落不会走到这里。"""
        if len(text) <= limit:
            return [text]
        pieces: list[str] = []
        rest = text
        while len(rest) > limit:
            window = rest[:limit]
            cut = -1
            for sep in ("\n", ". ", "! ", "? ", "。", "！", "？", "；", "; "):
                idx = window.rfind(sep)
                if idx > cut:
                    cut = idx + len(sep)
            if cut < limit // 3:
                cut = limit
            pieces.append(rest[:cut].strip())
            rest = rest[cut:].strip()
        if rest:
            pieces.append(rest)
        return [p for p in pieces if p]

    # ---------- public ----------
    def translate_texts(self, texts: list[str], target: str) -> list[TranslationResult]:
        """翻译一组文本。结果与输入一一对应；错误写入 result.error，不抛异常。"""
        cleaned = [clean_source_text(t) for t in texts]
        results: list[TranslationResult | None] = [None] * len(cleaned)

        # cache + 收集需要请求的条目（超长文本拆成子项）
        pending_indices: list[int] = []
        for i, text in enumerate(cleaned):
            if not text:
                results[i] = TranslationResult("", None)
                continue
            cached = self._cache_get(target, text)
            if cached is not None:
                results[i] = cached
            else:
                pending_indices.append(i)

        # 展开子项: (parent_index, sub_index, sub_count, sub_text)
        groups: list[tuple[int, list[str], list[TranslationResult | None]]] = []
        for i in pending_indices:
            pieces = self._split_long(cleaned[i])
            if len(pieces) == 1:
                groups.append((i, [cleaned[i]], [None]))
            else:
                groups.append((i, pieces, [None] * len(pieces)))

        # 平铺所有子项并分批
        flat: list[tuple[int, int, str]] = []
        for gi, (parent, pieces, subs) in enumerate(groups):
            for si, piece in enumerate(pieces):
                flat.append((gi, si, piece))

        # 每批控制在约 1100 字符 / 20 条以内
        batches: list[list[tuple[int, int, str]]] = []
        cur: list[tuple[int, int, str]] = []
        cur_chars = 0
        for entry in flat:
            n = len(entry[2])
            if cur and (cur_chars + n > 1100 or len(cur) >= 20):
                batches.append(cur)
                cur, cur_chars = [], 0
            cur.append(entry)
            cur_chars += n
        if cur:
            batches.append(cur)

        errors: list[str] = []
        for bi, batch in enumerate(batches):
            if bi:
                time.sleep(0.06)  # 温和节流，降低免费端点短时拥塞概率
            q_texts = [e[2] for e in batch]
            try:
                translations = self._post_batch(q_texts, target)
            except Exception as exc:  # noqa: BLE001
                log.warning("batch failed, falling back per item: %s", exc)
                translations = []
                for q in q_texts:
                    try:
                        translations.append(self._post_single_fallback(q, target))
                    except Exception as exc2:  # noqa: BLE001
                        translations.append(("", ""))
                        errors.append(str(exc2))
            for (gi, si, _q), (translated, detected) in zip(batch, translations):
                _parent, _pieces, subs = groups[gi]
                subs[si] = TranslationResult(translated.strip() if translated else "", detected or None,
                                             None if translated else "no translation")

        if errors:
            log.warning("translation had %s failed sub-requests; last=%s", len(errors), errors[-1])

        for gi, (parent, pieces, subs) in enumerate(groups):
            if any(s is None or (s.text == "" and s.error) for s in subs):
                fail = next((s.error for s in subs if s is not None and s.error), None) or "translation failed"
                results[parent] = TranslationResult(None, None, fail)
                continue
            text = " ".join(s.text for s in subs if s and s.text).strip()
            detected = next((s.detected for s in subs if s and s.detected), None)
            res = TranslationResult(text, detected)
            self._cache_put(target, cleaned[parent], res)
            results[parent] = res

        return [r if r is not None else TranslationResult(None, None, "translation failed") for r in results]

    def warmup(self) -> None:
        """可选：预热 DNS/TLS。静默失败。"""
        try:
            self.translate_texts(["hello"], "zh-CN")
        except Exception:  # noqa: BLE001
            pass

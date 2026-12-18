# Changelog

All notable changes to StillTranslate are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions use [Semantic Versioning](https://semver.org/).

## [1.1.0] — 2026-12-18

### Added

- Adaptive second OCR engine: bundled PP-OCRv5 mobile cyrillic recognition model via RapidOCR. When the default PP-OCRv6 result looks unreliable (average confidence low on a non-CJK page), the Cyrillic engine runs as well and its Cyrillic lines replace the default engine's garbled Latin lines.
- Public brand: **StillTranslate** (`stilltranslate.exe`), new vector-drawn app/tray icon (frosted frame, `A ⇄ 文`, snowflake accent).
- `translate_image_text` experimental config option (default `false`) for translating text on complex/image backgrounds with inpainting.

### Changed

- Stricter flat-background check (pixel distance <= 16 from dominant colour). Navigation bars, buttons and document text on solid surfaces are still translated; photos, game covers and gradient artwork are left untouched by default.
- Layout analysis improvements:
  - visual-row grouping now compares against row median centre/height instead of union-box overlap, so tall cover-art boxes no longer drag distant sidebar lines into one row;
  - all-caps headings are not merged into following sentence-case subtitles;
  - numeric/date metadata lines (download counts, dates, years) are not merged into titles/paragraphs;
  - inline gap threshold tightened and overlapping OCR boxes are never concatenated.
- Small UI labels (nav, tags) and large display titles now use ink height for font-size estimation more reliably; single-character blocks are no longer sent to translation.
- Expanded log: OCR/preprocessing time per screen and job stats are recorded.

### Fixed

- Russian (and other Cyrillic-language) pages: missing translation and garbled translations caused by the default PP-OCRv6 model not containing Cyrillic characters. Regression page: 80 blocks → 44 in-place replacements (v1.0.0: 24, mostly garbled).
- Game-cover/photo lettering being smeared by inpainting (e.g. DAWN OF WAR, MORTAL KOMBAT, STAR WARS OUTLAWS). These remain original artwork now.
- Card title/download count/date lines being glued together, headings being merged with subtitles, and sidebar rows being merged because of tall image text boxes.

### Known limitations

- Machine translation is still literal in places (`Гонки` → 「种族」 instead of 「竞速」); no glossaries or LLM context yet.
- The Google Translate free web endpoint (`translate.googleapis.com`) is unofficial, rate-limited and not reachable from every network. Only OCR text is sent; screenshots never leave the machine.
- Windows x64 only, built unsigned. Multi-monitor/mixed-DPI and RTL target languages are not tested.

## [1.0.0] — 2026-12-18

### Added

- Initial freeze-style in-place screen translator: `Ctrl+Alt+Z` full screen, `Ctrl+Alt+X` region select, `Esc` / right-click restore.
- Local RapidOCR PP-OCRv6 OCR, STranslate-inspired paragraph layout analysis, Google Translate batch endpoint with retry and per-item fallback.
- Pixel-level background colou sampling, ink-height font estimation, Qt text layout and reflow, click-through-free frozen overlay, system tray and settings window.
- 11 target languages; English demo page: 27 blocks replaced in place in ~1.3–2.8 s warm; Esc restores pixel-identical screen.

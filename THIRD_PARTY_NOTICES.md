# Third-Party Notices — StillTranslate 1.1.0

This product bundles the following third-party components. Full license texts for
most Python packages are included inside `_internal/*.dist-info/licenses/` in the
installed application folder (e.g. `rapidocr-3.10.1.dist-info`, `onnxruntime-1.32.0.dist-info`).

## 1. STranslate 2.0.12 (design reference / adapted heuristics)

- Project: https://github.com/STranslate/STranslate
- License: MIT — Copyright © 2022 zggsong <zggsong@foxmail.com>
- What we used: `app/layout.py` is a Python adaptation of STranslate's
  `Core/OcrLayoutAnalyzer.cs` paragraph/line-grouping heuristics (visual-line
  merging, paragraph-break rules, list/grid/standalone-control checks, reading
  order). `app/renderer.py` follows the general idea of STranslate's
  `ImageTranslateTextOverlayLayout` (erase line areas, fit translated text within
  original bounds, expand single-line blocks when necessary). No WPF code or
  binaries from STranslate are included in the packaged application; the overlay
  window, background sampling/inpainting, ink-height measurement, Qt renderer,
  pipeline, UI and translations are implemented separately for this project.
- The original STranslate license text is reproduced verbatim in `LICENSE.txt`.

## 2. RapidOCR 3.10.1 and PP-OCR models

- Project: https://github.com/RapidAI/RapidOCR
- License: Apache License 2.0 (RapidOCR); PP-OCRv6 detection/recognition models
  bundled by RapidOCR are distributed under their upstream license terms
  (PaddleOCR, Apache-2.0).
- Bundled files: `_internal/rapidocr/models/*.onnx`, `config.yaml`, `default_models.yaml`. This includes the PP-OCRv6 detection/recognition models and the PP-OCRv5 cyrillic recognition model (`cyrillic_PP-OCRv5_rec_mobile.onnx`) used by the adaptive bilingual OCR engine.

## 3. ONNX Runtime 1.32.0

- Project: https://github.com/microsoft/onnxruntime
- License: MIT — Copyright (c) Microsoft Corporation.
- Used for local CPU inference of the bundled OCR models.

## 4. Qt for Python / PySide6 6.12.1 and shiboken6

- Project: https://doc.qt.io/qtforpython-6/
- License: LGPLv3 / GPLv3 (Qt for Python components), Qt 6 under LGPLv3 (some
  modules under GPL/commercial). This application dynamically links to the
  unmodified PySide6/Qt DLLs bundled by PyInstaller; they can be replaced with
  compatible builds.
- Notices and license files: `_internal/PySide6/` and `_internal/shiboken6/` if
  present in the collected distribution, or https://www.qt.io/licensing/.

## 5. OpenCV (opencv-python-headless 5.1.0.95)

- Project: https://github.com/opencv/opencv-python
- License: Apache License 2.0 (OpenCV), MIT (Python wrapper packaging).
- Used only locally for background inpainting on textured image regions.

## 6. NumPy 2.5.5

- Project: https://numpy.org/
- License: BSD-3-Clause.

## 7. Pillow 13.0.0

- Project: https://python-pillow.github.io/
- License: HPND (Historical Permission Notice and Disclaimer).

## 8. Requests 2.34.2 (plus urllib3, certifi, idna, charset-normalizer)

- Project: https://requests.readthedocs.io/
- License: Apache-2.0 (requests), MIT (urllib3), MPL-2.0 (certifi), BSD-3-Clause (idna), MIT (charset-normalizer).

## 9. PyInstaller 6.22.3 and hooks

- Project: https://pyinstaller.org/
- License: GPLv2-or-later with the PyInstaller bootloader exception, which permits
  bundling and distributing generated executables under other licenses. Its bootloader
  is embedded in `stilltranslate.exe`; PyInstaller is used as a build tool only.

## 10. Other transitive dependencies bundled

- omegaconf 2.4.0 (BSD-3-Clause), PyYAML 6.0.5 (MIT), shapely 2.2.0 (BSD-3-Clause),
  pyclipper 1.4.0 (MIT), colorlog 6.12.0 (MIT), tqdm 4.70.2 (MPL-2.0 / MIT),
  protobuf 7.37.0 (BSD-3-Clause), flatbuffers 26.12.11 (Apache-2.0), packaging 26.4
  (Apache-2.0 or BSD-2-Clause), colorama 0.4.6 (BSD-3-Clause), pefile 2024.8.26 (MIT),
  altgraph 0.17.5 (MIT), setuptools 84.2.1 (MIT).
- License identifiers are as published by the respective projects; consult the
  package metadata inside `_internal` for full terms.

## 11. Assets made for this project

The application icon, UI layout, demo web page, generated landscape illustration,
screenshots and documentation were created for StillTranslate. They do not
include third-party stock photos or fonts; text is rendered with fonts installed
on Windows (Microsoft YaHei UI, Segoe UI, Yu Gothic UI, Malgun Gothic, etc.).



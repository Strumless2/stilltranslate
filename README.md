# StillTranslate · 定格译

**定格屏幕，原地翻译。**

StillTranslate is a Windows desktop screen translator. Press a hotkey, the screen freezes into a still frame, the text is recognized locally, translated online, and painted back **in place** — not in a pop-up window. Press `Esc` and the original screen returns.

![StillTranslate 主界面](screenshots/01_主界面.png)

![翻译前后对比：原文 vs 原位译文](screenshots/08_前后对比.png)

> 左：原文　·　右：按下 `Ctrl+Alt+Z` 后，整屏原地变成中文（英文演示页，27 处原位替换）。

## 特性

- **冻结式整屏 / 框选翻译**：`Ctrl+Alt+Z` 整屏冻结并翻译；`Ctrl+Alt+X` 拖动框选一块区域；`Esc` / 鼠标右键立即恢复原画面。
- **真正写回原位置**：按原文字框、原颜色、原对齐方式擦除原文并重新排版译文；不是浮窗、不是对照栏。
- **自适应双 OCR 引擎**：本地 RapidOCR PP-OCRv6（中、英、日、韩及多种拉丁语系）+ PP-OCRv5 cyrillic（俄语等西里尔文）。俄文页面自动启用第二引擎，中英文页面只用默认引擎；**截图不出本机**。
- **保留原图细节**：纯色界面（网页、应用、字幕条）擦除无痕；照片、封面、渐变背景上的艺术字默认保留原样，避免涂花（可由实验开关启用 inpaint）。
- **自动排版**：以截图里的真实墨迹高度估计原字号；二分搜索可放进原位置框的最大字号；中文标题避开「孤字」换行；空间不够时允许向下扩展并重新拟合。
- **即开即用的托盘程序**：关闭主窗口不退出；常驻托盘，随时按热键唤醒。无账号、无遥测、不保存截图。
- **11 种目标语言**：简体中文、繁體中文、English、日本語、한국어、Français、Deutsch、Español、Русский、Português、Italiano（源语言自动检测）。

## 下载安装

1. 前往本仓库的 **Releases** 页面，下载最新附件 `stilltranslate-1.1.0-win-x64.zip`。
2. 解压到任意文件夹（路径建议不含特殊字符），双击 `stilltranslate.exe`。
3. 首次启动会在程序目录创建 `data/`（配置与日志）。无需安装 Python 或任何运行库。

系统要求：**Windows 10 / 11 x64**，建议 8 GB 以上内存。当前构建是个人未签名构建（PyInstaller），SmartScreen 可能提示「未知发布者」，可选「更多信息 → 仍要运行」，或使用下方源码自行构建。

## 一分钟上手

1. 启动 `stilltranslate.exe`，主界面出现，程序同时常驻系统托盘。
2. 按 **`Ctrl + Alt + Z`**：整屏冻结翻译。约 0.05 秒冻结画面；顶部提示「正在识别屏幕文字…」，普通英文/中文界面约 1～3 秒、俄文密集页面约 4～6 秒后原位显示译文。
3. 按 **`Esc`** 或 **鼠标右键**：覆盖层消失，原画面恢复，底层应用从未被修改。

只翻一小块：按 **`Ctrl + Alt + X`**，拖动框选一块完整文字区域（边缘留一点空白），松开即只翻译并替换该区域；框选时 `Esc` / 右键取消。

也可以点击主界面两个大卡片，或右键托盘图标选择功能。要完全退出请右键托盘 →「退出 StillTranslate」。

## 效果截图

| 整屏原位翻译（加载中） | 整屏原位翻译（完成） |
| --- | --- |
| ![正在识别](screenshots/04_正在识别.png) | ![整屏翻译完成](screenshots/03_整屏原位翻译.png) |

| 框选区域 | 框选翻译完成 |
| --- | --- |
| ![框选区域](screenshots/05_框选区域.png) | ![框选翻译完成](screenshots/06_框选翻译完成.png) |

俄文游戏站反馈修复后的 1.1.0 效果（原文见 [`screenshots/09_俄文页翻译前.png`](screenshots/09_俄文页翻译前.png)）：

![俄文页 1.1.0 翻译结果](screenshots/10_俄文页1.1.0翻译后.png)

封面图、封面艺术字、评分和系统状态栏数字保持原样；导航、栏目标题、侧栏列表、日期与卡片标题在原位置变为中文。更多截图见 [`screenshots/`](screenshots/)（含日语目标效果与图标）。

## 它如何工作

按一次热键后的流程：

1. **冻结截屏** — Qt `QScreen.grabWindow` 抓取真实物理像素并立刻显示全屏置顶覆盖层（实测 0.04～0.06 秒）。
2. **本地双引擎 OCR** — 默认 PP-OCRv6 small；若结果置信度较低（典型如俄文被误认成拉丁乱码），自动追加 PP-OCRv5 mobile cyrillic 并在行级别合并，替换默认模型的乱码行；中日韩文字优先保留默认模型结果。模型全部随包内置，本机 CPU 推理。
3. **版面恢复** — 基于视觉行、行距、缩进、对齐、全大写标题、数字元数据等启发式规则恢复段落（段落/行分组思路参考并移植自 STranslate，MIT）。把并排卡片、日期、下载量等分开，不跨行误并。
4. **样式估计** — 从原截图像素采样背景主色、前景文字色，并从真实墨迹高度估计字号。
5. **擦除与修复** — 纯色背景填回真实底色；纹理/渐变/照片上的文字默认保留原图（`translate_image_text: true` 才启用实验性 inpaint）。
6. **原位重排** — 按目标语言选择字体（微软雅黑 UI、Yu Gothic UI、Malgun Gothic、Segoe UI 等），二分搜索最大可容纳字号，避免孤字换行，需要时向下扩展并重新拟合。
7. **在线翻译** — 将**OCR 后的纯文字**按约 20 条 / 1100 字符分批发送 Google 翻译免费网页端点；已是目标语言的文字保持原样。
8. **显示结果** — `Esc` / 右键仅关闭覆盖层，不修改原应用、原文件。

## 耗时花在哪里

以下为本机日志中的实测区间（按热键后）：

| 阶段 | 耗时 |
| --- | --- |
| 抓屏并立刻显示冻结画面 | 约 0.04～0.06 秒 |
| 本地 OCR + 合并 + 版面分析 | 1.1～4.1 秒（英文/德文常见 1～1.6 s；俄文双引擎 2～4 s） |
| Google 翻译往返 + 原位重绘 + 显示 | 0.1～3.6 秒（网络为最大变量；重复文本命中内存缓存时约 0.1 s） |
| 总等待 | 约 1.3～7.4 秒 |

程序启动时后台会预热双 OCR 引擎（约 2～4 秒）；刚启动立刻按热键可能包含这部分等待。框选小块区域会显著减少 OCR 文字量与网络批次。

## 设置

首次启动在程序目录创建 `data/config.json`。修改后用托盘退出并重新打开程序：

```json
{
  "target_language": "zh-CN",
  "hotkey_fullscreen": "Ctrl+Alt+Z",
  "hotkey_region": "Ctrl+Alt+X",
  "min_confidence": 0.55,
  "engine": "google_free",
  "translate_image_text": false
}
```

- `target_language`：`zh-CN` 简体中文、`zh-TW` 繁體中文、`en` 英语、`ja` 日语、`ko` 韩语、`fr` 法语、`de` 德语、`es` 西班牙语、`ru` 俄语、`pt` 葡萄牙语、`it` 意大利语。主界面「译成」下拉框可直接切换并立即写回。
- 热键写法：`Ctrl` / `Alt` / `Shift` / `Win` 用 `+` 连接，最后一位是 `A-Z` / `0-9` / `F1-F24`。若被其他程序占用，主界面底部会有黄色提示，仍可用卡片或托盘菜单。
- `min_confidence`：OCR 置信度过滤阈值，默认 0.55；噪声多时可调到 0.65～0.75。
- `translate_image_text`：默认 `false`，保留照片/封面/渐变上的艺术字；设为 `true` 会尝试 inpaint 后覆盖，属于实验能力，复杂图可能有涂抹或残影。
- 框选时请把完整文字块框进去并留一点边；选区切过一行会留下半截原文。
- 日志：`data/logs/stilltranslate.log`（仅运行统计与错误，不保存 OCR 文本与截图）。

## 隐私与网络

- **截图不出本机**：抓屏、OCR、版面分析、背景取色/修复、重排全部本地完成。
- **只发送 OCR 后的文字**到 Google 翻译免费网页端点 `translate.googleapis.com/translate_a/t`（失败回退 `translate_a/single`）；不上传截图，无账号、无遥测、不落盘保存截图。
- 翻译需要联网。本版本未集成离线翻译模型；断网时冻结层会提示翻译暂不可用，按 `Esc` 恢复。
- `translate.googleapis.com` 在不同网络/地区的可达性不同，也可能被限流；免费端点无 SLA，请勿依赖它做商业关键翻译。连不上时程序会重试并逐条降级，最终保持原画面并提示。
- 机器翻译是逐块调用免费端点，缺少整页语境，个别词会生硬（如俄文 `Гонки` 直译为「种族」而非「竞速」）；这是翻译服务限制，不是排版错误。

## 已知边界

- 这是**视觉层**的原位替换：底层应用/网页文字本身未变，复制粘贴仍是原文，按钮仍按原应用逻辑响应；冻结期间覆盖层不响应点击。
- **冻结式**：显示的是按热键瞬间的静止帧；后台视频进度继续走，按 `Esc` 回到实时画面。它不是持续实时跟随的字幕翻译；实时场景可配合 Translumo 等工具。
- 独占全屏游戏、DRM 保护视频可能截不到或覆盖不了；普通窗口、浏览器、桌面应用和边框窗口游戏通常可用。
- 多显示器按 Qt 屏幕列表实现（每屏一个覆盖层），但主要在单块 2560×1600 @150% 屏幕上验证；混合 DPI 多屏未实测。
- 目标语言未包含阿拉伯语/希伯来语等 RTL 语言。
- 版面分组是启发式：极密的异形排版可能仍有少量合并/位置偏差；OCR 偶尔会把紧邻的两个短标题识别成一个框。
- 当前为未签名构建。

## 从源码构建

需要 Windows x64、Python 3.12（或 uv 托管的 3.12）：

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
# 直接运行
.venv\Scripts\python.exe launcher.py
# 重新生成图标（可选，需要 PySide6 + Pillow）
.venv\Scripts\python.exe make_assets.py
# 打包
.venv\Scripts\pyinstaller.exe --noconfirm --clean --windowed --onedir --name stilltranslate `
  --icon assets\icon.ico --add-data "assets;assets" --collect-all rapidocr launcher.py
```

产物在 `dist\stilltranslate\stilltranslate.exe`。模型（含 7.7 MB 的 `cyrillic_PP-OCRv5_rec_mobile.onnx`）由 `--collect-all rapidocr` 一并打入 `_internal\rapidocr\models`。

目录：

```text
app/
  main.py         入口 / 托盘 / 单实例 / 本地 IPC
  window.py       无边框主界面
  controller.py   截屏、覆盖层与状态机
  overlay.py      冻结覆盖层 / 框选层绘制
  pipeline.py     后台 QThread 流水线
  ocr_engine.py   自适应双 RapidOCR 引擎与行级合并
  layout.py       版面分析（移植/改进自 STranslate 规则）
  renderer.py     取色、墨迹测高、背景修复、原位排版
  translator.py   Google 批量翻译、缓存、重试、逐条降级
  hotkeys.py      Win32 RegisterHotKey + 原生事件过滤
  config.py       配置、语言与字体映射
assets/           图标与 chevron
screenshots/      真实运行与回归截图
launcher.py       入口
make_assets.py    以 Qt 矢量方式生成图标
requirements.txt  固定依赖版本
```

## 验证摘要（v1.1.0）

- 本机：Windows 11 中文版 10.0.26300，2560×1600 物理分辨率，系统缩放 150%，单显示器。
- 英文演示页：冻结层约 0.05 秒出现；27 处正文/导航/卡片/题注全部原位重排；不同次运行总耗时 1.3～2.8 秒；按 `Esc` 后恢复画面与按热键前逐像素一致（PNG SHA-256 相同）。
- 俄文游戏站回归：80 个文字块 → 47 个候选 → **44 处原位重绘、3 处同语言跳过、14 处纹理背景艺术字/数字等有意跳过、0 失败**，约 4.35 秒；旧版 1.0.0 仅 24 处且文字/封面被涂花。
- 自适应双引擎：英文页只用默认模型（30 items，约 1.0～1.4 s）；中文页跳过第二引擎（98 items，约 1.8～2.0 s）；俄文页合并后 85 items → 80 blocks（西里尔字母 360 个）。
- 日语目标：27 块全部以 Yu Gothic UI 绘制成功；框选区域：只替换选中区域的 7 块，其余保持英文。
- 限制：自动化测试环境无法向真实桌面注入物理键盘热键，因此热键链路由 `RegisterHotKey` 成功注册 + `WM_HOTKEY` 消息全链路验证；多显示器与 RTL 语言未实测。

## 许可与致谢

- 本项目代码与自制素材：**MIT**，见 [`LICENSE.txt`](LICENSE.txt)。
- **STranslate 2.0.12**（<https://github.com/STranslate/STranslate>，MIT，Copyright © 2022 zggsong）——段落/行分组思路、若干阈值与矢量覆盖重排方向参考并移植了其开源实现；详见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。
- RapidOCR（Apache-2.0）、ONNX Runtime（MIT）、PySide6 / Qt（LGPLv3，动态链接）、OpenCV（Apache-2.0）等依赖及其许可见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。
- UI 图标、演示页与插画由本项目生成，不含第三方素材。

如果它帮到了你，欢迎 Star、提 Issue 或 PR。

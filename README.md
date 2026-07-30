# md2pdf

> **Convert Markdown / Word to beautifully typeset PDF.**
> 批量把 Markdown 和 Word 转成排版精美的 PDF，支持自定义样式、实时预览、离线运行。

![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)
![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)
![Docker](https://img.shields.io/badge/docker-ready-blue.svg)
![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)

[English](#english) | [中文](#中文)

---

## English

### ✨ Features

- **Two conversion modes**: Markdown → PDF (via pandoc + WeasyPrint) and Word → PDF (via pandoc + XeLaTeX)
- **Batch processing**: upload a ZIP archive or an entire folder
- **Live preview**: see your PDF before committing to a full conversion
- **Rich style customization**:
  - Font family, size, page margin, line height, text alignment
  - Text/heading/link colors
  - 8 code highlight themes
  - 4 preset themes (default / academic / modern / elegant)
  - **Header / footer text + page number** (CSS `@page` rules)
  - **MathJax support** for inline math (`$E=mc^2$`) and display math (`$$...$$`)
  - **Image size limits** to control output PDF size
  - **Merge multiple files into a single PDF**
- **Error-friendly UX**: every error has a code, a plain message, and an actionable suggestion
- **Real-time progress** via WebSocket (falls back to polling if `flask-sock` is not installed)
- **Built-in PDF.js viewer** so the preview works on any browser (including mobile and locked-down corporate machines)
- **Service survives restart**: completed tasks on disk are recovered into memory on boot
- **Chinese-friendly ZIPs**: results use UTF-8 filenames (no more `涓枃鏂囦欢` gibberish)
- **PWA installable**: install it as a desktop app
- **Light / dark theme** with system preference detection
- **Bilingual UI** (中文 / English), auto-detected from browser
- **Task auto-cleanup**: 24h TTL, sweep on boot
- **Resource guards**:
  - ZIP-bomb protection (uncompressed ratio + total size limits)
  - Path traversal protection
  - Conversion timeout (3 min per task)

### 📦 Quick Start

#### Option A: Docker (recommended)

```bash
cd Docker
docker-compose up --build
```

Then open <http://localhost:8000>

#### Option B: Local Python

**System requirements**

- Python 3.10+
- [pandoc](https://pandoc.org/installing.html) 2.x or newer
- (For Word → PDF) XeLaTeX: install `texlive-xetex` and `texlive-lang-chinese`
- (For WeasyPrint) System libraries: see [WeasyPrint installation](https://doc.courtbouillon.org/weasyprint/stable/first_steps.html#installation)

**Install**

```bash
git clone https://github.com/<your-username>/md2pdf.git
cd md2pdf
pip install -r requirements.txt
python app.py
```

Then open <http://127.0.0.1:5000>

### 🎯 Usage

1. Open the web UI
2. **Choose mode**: Markdown → PDF or Word → PDF
3. **Upload files**:
   - Either a single ZIP archive (recommended for many files)
   - Or a folder of `.md` / `.markdown` / `.docx` / `.doc` files
4. **Customize style** (Markdown mode only):
   - Pick a preset theme, or tweak individual options
   - See changes live in the preview pane
   - Click 👁 on any completed file to preview with the embedded PDF.js viewer
5. **Click "Start Conversion"**
6. **Download** the result ZIP or individual PDF files

### 🏗 Architecture

```
markdown2pdf/
├── app.py                     # Entry point: `python app.py`
├── md2pdf/                    # Backend package
│   ├── __init__.py
│   ├── app_factory.py         #   Flask app factory + global error handlers
│   ├── config.py              #   Centralized config & limits
│   ├── routes.py              #   HTTP routes
│   ├── ws.py                  #   WebSocket progress (optional)
│   ├── tasks.py               #   Task state store + TTL cleanup
│   ├── renderer.py            #   Markdown→HTML→PDF, Word→PDF
│   ├── worker.py              #   Background conversion thread + timeout
│   ├── fonts.py               #   System font detection
│   ├── errors.py              #   AppError + error code classification
│   └── utils.py               #   File / ZIP / path / image utilities
├── templates/
│   └── index.html             # SPA-style single page
├── static/
│   ├── css/style.css          # Light/dark theme via CSS variables
│   ├── js/
│   │   ├── app.js             #   Main client logic
│   │   ├── i18n.js            #   Bilingual strings
│   │   └── options.js         #   Dropdown options + style presets
│   ├── icon.svg               # Brand icon
│   └── manifest.json          # PWA manifest
├── md2pdf/samples/            # Built-in example .md files
├── tests/                     # Smoke + E2E tests
│   ├── test_smoke.py          #   36 unit / integration tests
│   └── test_e2e.py            #   End-to-end HTTP test
├── Docker/
│   ├── Dockerfile             # Multi-stage production build
│   └── docker-compose.yaml
├── requirements.txt           # Runtime deps
├── requirements-dev.txt       # Dev deps (pytest)
├── LICENSE                    # MIT
├── CHANGELOG.md
└── README.md
```

### 🔌 API Reference

| Method | Path | Description |
|--------|------|-------------|
| GET    | `/`                                 | Render UI |
| GET    | `/healthz`                          | Liveness probe (returns `{"status":"ok","version":"2.0.0"}`) |
| GET    | `/sample/<name>`                    | Download a built-in sample `.md` |
| POST   | `/prepare_upload`                   | Upload files (multipart, returns `task_id`) |
| POST   | `/append_files/<task_id>`           | Append more files to an existing task |
| POST   | `/preview`                          | Generate a preview PDF for a single file |
| POST   | `/start_conversion`                 | Start full conversion (returns `task_id`) |
| GET    | `/status/<task_id>`                 | Poll status (also returns accumulated logs) |
| WS     | `/ws/<task_id>`                     | Real-time status push (falls back to polling) |
| GET    | `/download/<task_id>`               | Download the whole result ZIP |
| GET    | `/download/<task_id>/csv`           | Download the CSV summary report only |
| GET    | `/download/<task_id>/file/<rel>`    | Download a single converted PDF |
| GET    | `/preview_result/<task_id>/<rel>`   | Stream a single PDF for `<iframe>` |
| GET    | `/preview_inline/<task_id>/<rel>`   | Embedded PDF.js viewer page (browser-agnostic) |

All errors return JSON in the shape:

```json
{
  "error": "Word 转换需要 XeLaTeX，但系统未找到。",
  "code": "xelatex_missing",
  "suggestion": "请安装 texlive-xetex 和 texlive-lang-chinese。"
}
```

### 🧪 Development

```bash
pip install -r requirements-dev.txt

# Run unit + integration tests
python tests/test_smoke.py

# Run end-to-end HTTP test
python tests/test_e2e.py
```

### ⚠ Known Limitations

- **MathJax in WeasyPrint**: WeasyPrint does not execute JavaScript, so the embedded MathJax won't actually render math expressions. For real math rendering, use Pandoc's LaTeX math output with XeLaTeX, or pre-render to SVG with `mathjax-node`. We're tracking this.
- **Word conversion quality**: pandoc + XeLaTeX can lose complex Word features (macros, advanced tables, comments). For pixel-perfect Word conversion, consider a dedicated headless LibreOffice pipeline.
- **Image compression**: requires optional `Pillow`. Without it, images are passed through unchanged.
- **PWA offline mode**: the `manifest.json` is in place, but we don't ship a service worker yet — full offline requires adding one.

### 🤝 Contributing

PRs are welcome! Please:

1. Fork & create a feature branch
2. Add tests for new behavior
3. Make sure `tests/test_smoke.py` and `tests/test_e2e.py` both pass
4. Keep the codebase bilingual-friendly if you add user-facing strings

### 📄 License

[Apache 2.0](LICENSE)

---

## 中文

### ✨ 功能特点

- **两种转换模式**：Markdown → PDF（pandoc + WeasyPrint）、Word → PDF（pandoc + XeLaTeX）
- **批量处理**：上传 ZIP 压缩包或整个文件夹
- **实时预览**：转换前先看效果
- **丰富的样式定制**：
  - 字体、字号、页边距、行距、对齐
  - 正文/标题/链接颜色
  - 8 套代码高亮主题
  - 4 套预设主题（默认 / 学术论文 / 现代简洁 / 优雅书卷）
  - **页眉 / 页脚文字 + 页码**（CSS `@page` 实现）
  - **数学公式** 支持（行内 `$E=mc^2$`、行间 `$$...$$`）
  - **图片尺寸限制**（控制输出 PDF 大小）
  - **多文件合并为单个 PDF**
- **错误友好提示**：每个错误都有 `code` + 错误信息 + 可操作建议
- **实时进度**（WebSocket 优先，没装则回退轮询）
- **内置 PDF.js 预览器**：在所有浏览器（含移动端、锁插件的公司电脑）都能用
- **服务重启可恢复**：磁盘上的已完成任务启动时自动恢复
- **中文友好的 ZIP**：结果用 UTF-8 文件名，Windows 工具解压不再乱码
- **可安装为桌面应用**（PWA）
- **明暗主题**（跟随系统）
- **中英双语界面**（自动检测浏览器）
- **任务自动清理**：24h TTL，启动时清扫
- **资源防护**：
  - 防 zip bomb（解压比 + 总大小限制）
  - 防路径穿越
  - 单任务转换超时（3 分钟）

### 📦 快速开始

#### 方式 A：Docker（推荐）

```bash
cd Docker
docker-compose up --build
```

访问 <http://localhost:8000>

#### 方式 B：本地 Python

**系统要求**

- Python 3.10+
- [pandoc](https://pandoc.org/installing.html) 2.x 或更新
- （Word → PDF 需要）XeLaTeX：安装 `texlive-xetex` 和 `texlive-lang-chinese`
- （WeasyPrint 需要）系统库：参考 [WeasyPrint 安装文档](https://doc.courtbouillon.org/weasyprint/stable/first_steps.html#installation)

**安装**

```bash
git clone https://github.com/<your-username>/md2pdf.git
cd md2pdf
pip install -r requirements.txt
python app.py
```

访问 <http://127.0.0.1:5000>

### 🎯 使用说明

1. 打开网页
2. **选择模式**：Markdown → PDF 或 Word → PDF
3. **上传文件**：
   - 单个 ZIP 压缩包（推荐，文件多时）
   - 或一个含 `.md` / `.markdown` / `.docx` / `.doc` 的文件夹
4. **调整样式**（仅 Markdown 模式）：
   - 选预设主题，或逐项调
   - 在右侧预览区看实时效果
   - 转换完成后点 👁 用内置 PDF.js 预览任意文件
5. **点"开始转换"**
6. **下载**整个 ZIP 或单个 PDF

### 🔌 API 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| GET  | `/`                                 | 渲染 UI |
| GET  | `/healthz`                          | 健康检查（返回 `{"status":"ok","version":"2.0.0"}`） |
| GET  | `/sample/<name>`                    | 下载内置示例 `.md` |
| POST | `/prepare_upload`                   | 上传文件（multipart，返回 `task_id`） |
| POST | `/append_files/<task_id>`           | 向已有任务追加文件 |
| POST | `/preview`                          | 为单个文件生成预览 PDF |
| POST | `/start_conversion`                 | 开始转换（返回 `task_id`） |
| GET  | `/status/<task_id>`                 | 轮询状态（含累积日志） |
| WS   | `/ws/<task_id>`                     | 实时状态推送（回退轮询） |
| GET  | `/download/<task_id>`               | 下载结果 ZIP |
| GET  | `/download/<task_id>/csv`           | 仅下载 CSV 汇总报告 |
| GET  | `/download/<task_id>/file/<rel>`    | 下载单个 PDF |
| GET  | `/preview_result/<task_id>/<rel>`   | 流式返回单个 PDF（给 `<iframe>`） |
| GET  | `/preview_inline/<task_id>/<rel>`   | PDF.js 内嵌预览页（兼容所有浏览器） |

所有错误返回统一 JSON：

```json
{
  "error": "Word 转换需要 XeLaTeX，但系统未找到。",
  "code": "xelatex_missing",
  "suggestion": "请安装 texlive-xetex 和 texlive-lang-chinese。"
}
```

### 🧪 开发

```bash
pip install -r requirements-dev.txt

# 跑单元 + 集成测试
python tests/test_smoke.py

# 跑端到端测试
python tests/test_e2e.py
```

### ⚠ 已知限制

- **WeasyPrint 不支持 MathJax**：WeasyPrint 不执行 JavaScript，所以嵌入的 MathJax 不会真正渲染公式。要真正渲染数学公式：用 Pandoc 的 LaTeX 数学输出 + XeLaTeX，或用 `mathjax-node` 预渲染为 SVG。我们正在跟踪。
- **Word 转换质量**：pandoc + XeLaTeX 可能丢失 Word 复杂功能（宏、高级表格、批注）。要像素级 Word → PDF 转换，建议用 headless LibreOffice。
- **图片压缩**：需要可选的 `Pillow`。没装就原样输出。
- **PWA 离线模式**：`manifest.json` 已就位，但还没加 service worker——完整离线需要再加一个。

### 🤝 贡献

欢迎 PR！请：

1. Fork & 创建功能分支
2. 为新行为加测试
3. 确保 `tests/test_smoke.py` 和 `tests/test_e2e.py` 都通过
4. 改用户可见字符串时保持中英双语

### 📄 许可证

[Apache 2.0](LICENSE)

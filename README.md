# md2pdf 3.1

> **把 Markdown / Word 变成专业排版的 PDF。**
> 公式矢量渲染、代码高亮、宽表格不溢出、目录页码水印一次到位。批量上传，**完全离线**，可私有化部署与白标。

![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)
![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)
![Engine](https://img.shields.io/badge/engine-Chromium%20%2B%20LibreOffice-informational.svg)
![Docker](https://img.shields.io/badge/docker-ready-blue.svg)

[English](#english) | [中文](#中文)

---

## 中文

### 它解决什么问题

同类工具「能转但不好看」：公式变成源码、宽表溢出页面、跨页表格丢表头、页眉页码错位。
md2pdf 3.x 把这些当作可验收的质量判据，用**无头 Chromium 打印**保证完整 CSS / 公式 / 字体支持：

| 能力 | 说明 |
|------|------|
| **公式矢量渲染** | 离线 KaTeX（内嵌 `static/vendor/katex`），PDF 提取文本不残留 `$` / `\frac`，公式区不跨页截断 |
| **代码高亮** | Pygments 12 套主题（浅色 6 / 深色 6），可选行号、长行换行 |
| **表格** | 宽表自适应不溢出，跨页自动重复表头 |
| **分页控制** | 标题不孤立页尾、图片/代码块不被切断、H1 分页可选 |
| **页眉页脚** | 文字 + 页码（当前/总页数），格式可配 |
| **中文字体** | 系统 CJK 字体自动探测与回退，缺字不会变成方框 |
| **Word 转换** | LibreOffice 无头转换，保留标题/表格/图片/页眉页脚；缺失时 mammoth 降级并明确提示 |
| **5 套排版模板** | 学术论文 / 商务报告 / 技术文档 / 简洁通用 / 经典默认，支持自定义模板落盘 |
| **零门槛上手** | ZIP / 直接多选文件 / 整个文件夹 / 直接粘贴 Markdown；首页「一键体验示例」载入示例即出预览 |
| **商业能力** | 并发队列 + 取消、任务持久化与历史页、ZIP/单文件/合并下载、水印、自动目录、结果汇总表 |
| **集成** | REST API + API Key + 每日额度 + 统一错误码 `code/message/suggestion` + 同步转换接口 |
| **白标** | `config/brand.json` 单一配置文件（产品名/LOGO/主题色/版权/上限） |

### 界面预览

| 工作台（浅色） | 工作台（暗色 · 粘贴 Markdown） |
|---|---|
| ![工作台](docs/screenshots/workbench.png) | ![暗色主题](docs/screenshots/workbench-dark.png) |

| 转换结果（统计 + 逐文件预览/下载） | 任务历史 | 实际产出 PDF（公式 + 表格） |
|---|---|---|
| ![转换结果](docs/screenshots/result.png) | ![历史任务](docs/screenshots/history.png) | ![PDF 输出](docs/screenshots/pdf-output.png) |

> 以上截图均取自本仓库真实运行界面（`python app.py` 后上传 / 粘贴示例文档转换得到），
> PDF 截图由实际产出的 `advanced.pdf` 第 3 页渲染而来。

### 快速开始

#### 方式 A：Docker（推荐）

```bash
cd Docker
docker compose up --build -d
# 打开 http://localhost:8000
```

镜像内置 Chromium（主渲染引擎）、LibreOffice（Word 转换）与 Noto CJK 字体，**不依赖外网 CDN**。

#### 方式 B：本地 Python

```bash
python -m pip install -r requirements.txt
python -m playwright install chromium      # 主渲染引擎
python app.py                              # http://127.0.0.1:5000
```

可选组件：

- **LibreOffice** —— Word → PDF 需要（Windows 装官方安装包；Linux `apt install libreoffice-writer`）。
  未安装时 Word 模式会降级为 mammoth（丢失页眉页脚）并明确提示。
- **WeasyPrint 系统库** —— 仅在 Chromium 不可用时作为降级引擎使用。

### 使用流程

1. 选择模式：Markdown 或 Word
2. 选择上传方式：ZIP 压缩包 / 选择文件（`.md`、`.docx` 可多选，无需打包）/ 文件夹 / 直接粘贴 Markdown
   （单包上限默认 100MB，粘贴文本按 UTF-8 上限默认 2MB）
3. 选择排版模板 → 调整字体/页眉页脚/目录/水印 → 右侧实时预览
4. 开始转换 → 查看结果汇总表 → 逐文件预览 / 下载 ZIP / 单文件 / 合并 PDF / 汇总 CSV

首页「一键体验示例」把示例文档直接送进粘贴流程并生成预览，无需准备任何文件即可看到排版效果。

历史任务页（`/history`）支持查看、重跑、删除与批量下载；服务重启后任务与结果仍在。

### 配置

| 位置 | 内容 |
|------|------|
| `config/brand.json` | 白标：产品名、LOGO、主题色、版权、API Key、上限 |
| `user_templates/*.json` | 自定义排版模板 |
| 环境变量 | 见下表 |

| 变量 | 默认 | 说明 |
|------|------|------|
| `MD2PDF_PORT` | 5000 | 服务端口 |
| `MD2PDF_MAX_UPLOAD_MB` | 100 | 单次上传上限 |
| `MD2PDF_MAX_CONCURRENT` | 3 | 并发转换数，超出排队 |
| `MD2PDF_MAX_QUEUE` | 100 | 队列上限 |
| `MD2PDF_CONVERSION_TIMEOUT` | 180 | 单文件转换硬超时（秒） |
| `MD2PDF_TASK_TTL_SECONDS` | 604800 | 任务保留时长（7 天） |
| `MD2PDF_RENDER_ENGINE` | auto | `auto` / `chromium` / `weasyprint` |
| `MD2PDF_MAX_TOTAL_UNCOMPRESS_MB` | 1024 | ZIP 解压后总大小上限 |
| `MD2PDF_MAX_TEXT_KB` | 2048 | 粘贴 Markdown 文本上限（KB，按 UTF-8 字节计） |
| `MD2PDF_MAX_ZIP_ENTRIES` | 5000 | ZIP 条目数上限 |
| `MD2PDF_SOFFICE` | 空 | 手动指定 LibreOffice 可执行文件 |

### API

契约文档见仓库内 `ai-docs/API_Contract/01_REST_API契约.md`，健康检查 `/api/v1/ping`。

```bash
curl -H "X-API-Key: md2pdf-dev-key" http://127.0.0.1:5000/api/v1/tasks
curl -H "X-API-Key: md2pdf-dev-key" -F file=@report.md -F 'style={"theme":"report"}' \
     http://127.0.0.1:5000/api/v1/convert/sync -o report.pdf
```

### 测试

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

测试真正产出 PDF 并做文本断言（公式无源码残留、宽表页数与尺寸、页眉页脚页码、目录页码、
代码高亮多色、模板体系），另覆盖并发队列、取消、任务持久化、路径穿越、ZIP 炸弹、
超大文件、API 鉴权与统一错误响应，以及粘贴 Markdown 建任务、直接选文件上传、
历史预览入口与中英双语词典完整性（`pytest -q` 共 103 个用例）。

### 已知限制

1. **Word 保真依赖 LibreOffice**：未安装时降级 mammoth，页眉页脚与复杂版式会丢失（UI 会提示）。
2. **公式渲染依赖 Chromium**：仅当 Chromium 不可用才降级 WeasyPrint，此时公式不渲染
   （结果里会标注实际引擎，不会静默产出源码）。
3. **自动目录页码**基于「目录块独占一页」的重渲染偏移计算；若未来目录与正文同页需改用 `target-counter`。
4. 不支持 PDF 编辑、OCR、扫描件识别、在线支付与多租户隔离（本期范围外）。
5. 单机文件系统存储任务与模板，未接入对象存储 / 数据库（便于私有化迁移）。

---

## English

### What it does

Turns Markdown / Word into **professionally typeset PDF** using headless Chromium printing:
vector math (offline KaTeX), syntax highlighting (12 themes), wide tables that never overflow
with repeated headers across pages, configurable page breaks, header/footer with page numbers,
CJK font fallback, 5 layout templates, batch queue with cancellation, persistent task history,
watermark, auto TOC, ZIP/single/merged downloads, and a REST API with API keys.

Zero-friction entry points: pick individual files (no zipping), paste Markdown straight into
the workbench, or hit **Try the demo** on the landing page to load the sample document and
get a live preview immediately.

### Quick start

```bash
# Docker
cd Docker && docker compose up --build -d     # http://localhost:8000

# Local
python -m pip install -r requirements.txt
python -m playwright install chromium
python app.py                                  # http://127.0.0.1:5000
```

LibreOffice is required for Word → PDF (graceful fallback to mammoth otherwise).

### Configuration & API

White-label everything in `config/brand.json`; runtime limits via `MD2PDF_*` environment
variables. REST API lives under `/api/v1` with stable `code/message/suggestion` error payloads.

### Known limitations

Word fidelity depends on LibreOffice; math rendering requires Chromium (transparent fallback to
WeasyPrint reports the engine used). Auto-TOC page numbers assume the TOC occupies its own page.
No PDF editing / OCR / multi-tenant billing in this release.

---

## 目录结构

```
app.py                 入口
version.py             版本号
config/brand.json      白标配置
md2pdf/                后端（渲染 / 任务 / API / 路由）
  engine.py            Chromium 主引擎 + WeasyPrint 降级
  markdown_render.py   Markdown → HTML（公式 / 高亮 / 表格）
  layout.py            CSS 与页眉页脚模板
  themes.py            排版模板体系
  jobs.py              并发队列与取消
  tasks.py             任务状态与持久化
  api.py               REST API
templates/             页面模板（index / history / error / 404）
static/                样式、脚本、离线 KaTeX
tests/                 pytest（质量基线 / 商业化能力 / 体验增强 / smoke / e2e）
docs/screenshots/      README 界面截图（真实运行产物）
ai-docs/               需求、设计、API 契约、测试与缺陷（本地文档区）
```

## License

Apache 2.0

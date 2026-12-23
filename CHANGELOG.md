# CHANGELOG

## [3.1.0] — 2026-12

体验增强版本：不改变现有接口与产物，只让「把文档变成 PDF」这一步更短。

### 新增

- **直接粘贴 Markdown 转换**：工作台上传区新增「粘贴 Markdown」方式（`POST /prepare_text`），
  粘贴内容 + 文件名即可建任务，预览、模板、转换、下载与上传流程完全一致；
  文本上限默认 2MB（`MD2PDF_MAX_TEXT_KB`），新增错误码 `empty_content`。
- **直接选择文件上传**：新增「选择文件」方式（`upload_type=files`），`.md` / `.docx` 可多选，
  不必先打成 ZIP；后端与文件夹上传共用同一落盘校验流程。
- **一键体验示例**：首页按钮载入示例文档走粘贴流程并自动生成预览，零准备即可看到排版效果。
- **结果逐文件预览**：结果汇总表与历史任务页增加「预览」入口（浏览器原生 PDF 预览）。
- 示例文档更新：`md2pdf/samples/basic.md`、`advanced.md` 改为与 3.0 渲染链路一致的
  真实内容（数学公式、表格、多语言代码块），并与 3.0 实际能力对齐。
- 测试：新增 `tests/test_experience.py`（粘贴建任务、文件上传、历史预览字段、
  i18n 中英词典与模板引用完整性），全量 103 个用例。

### 修复

- 模式卡片标题与说明挤在同一行（缺失块级排版）。
- 文件标签 / 结果表文件图标在首页不显示（缺少 `#i-file` 图标符号）。
- 结果表下载链接显示为 `action_download` 原文（缺少 i18n 词条）。
- 转换完成后重复弹出「结果已生成」toast（轮询迟到回包重复渲染终态）。
- toast 容器停靠在右下角，遮住刚生成结果的「操作」列，改为右上角停靠。

### 改进

- 英文界面补齐残留中文硬编码（队列位置、并发统计、引擎、页数、文件操作等）。
- 历史任务页操作按钮与搜索框补齐中英文无障碍标签。

## [3.0.0] — 2026-11

### 破坏性变更

- **渲染引擎切换**：Markdown → PDF 由 WeasyPrint 改为 **无头 Chromium（Playwright）**，
  WeasyPrint 降级为备用引擎。原因：WeasyPrint 不执行 JavaScript，无法渲染公式。
- **Word 转换链路切换**：pandoc + XeLaTeX → **LibreOffice 无头转换**（缺失时 mammoth 降级）。
- **API**：新增 `/api/v1` 命名空间与 API Key 鉴权；统一错误响应补齐 `ok/message`
  字段（`error` 字段保留，旧前端不受影响）。
- **任务队列**：`/start_conversion` 改为异步入队，新增 `/cancel/<task_id>`。

### 新增

- 质量基线：公式矢量渲染（离线 KaTeX）、代码高亮 12 套主题（浅 6 / 深 6）、
  行号与长行换行、宽表自适应与跨页表头重复、H1 分页开关、页眉页脚 + 页码、
  中文字体回退、5 套排版模板。
- 商业能力：并发上限 + 排队、任务取消、任务持久化与历史页（查看/重跑/删除/批量下载）、
  ZIP / 单文件 / 合并 PDF 下载、水印、自动目录（带页码）、结果汇总 CSV、
  REST API + API Key + 每日额度、同步转换接口、白标配置 `config/brand.json`。
- 前端：全新设计系统（中性灰阶 + 单一强调色、明暗主题、三档响应式）、
  模板卡片选择、预览骨架屏、队列进度、结果汇总表、历史任务页、
  统一 toast / 模态框 / 错误码文案、键盘可达与 `:focus-visible`。
- 测试：新增 `tests/test_quality.py`（真实 PDF 文本断言）与 `tests/test_commercial.py`
  （队列/取消/持久化/安全/API/白标），全量 90 个用例。

### 变更

- 错误码体系重构：稳定错误码 + 中文 `suggestion`，新增 `engine_unavailable`、
  `libreoffice_missing`、`queue_full`、`zip_bomb`、`task_cancelled`、
  `too_many_files` 等。
- 安全加固：ZIP 条目数上限、扩展名白名单、上传目录隔离、转换硬超时。
- 配置集中化：所有限制走环境变量，白标走单一 JSON 文件。
- 文档：重写 README，新增后端架构 / 前端设计规范 / API 契约 / 差距清单。

### 移除

- Pandoc `--highlight-style` 代码高亮链路（改用 Pygments，主题可控且深浅分明）。
- Mozilla PDF.js CDN 预览（离线要求，改为浏览器原生 PDF 渲染 + 本地 iframe 页面）。
- XeLaTeX 依赖（Docker 镜像体积显著下降）。

### 迁移说明

- 旧任务目录（无 `task.json`）仍可通过结果 ZIP 被识别并恢复到历史列表。
- 旧样式字段 `enable_mathjax` 保留兼容（等价于 `enable_math`）；
  `code_theme` 若为旧 pandoc 主题名，会自动回退到默认 GitHub 主题。

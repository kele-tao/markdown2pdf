# CHANGELOG

## [3.0.0] — 2026-11

### 破坏性变更

- **渲染引擎切换**：Markdown → PDF 由 WeasyPrint 改为 **无头 Chromium（Playwright）**，
  WeasyPrint 降级为备用引擎。原因：WeasyPrint 不执行 JavaScript，无法渲染公式。
- **Word 转换链路切换**：pandoc + XeLaTeX → **LibreOffice 无头转换**（缺失时 mammoth 降级）。
- **API**：新增 @TICK/api/v1@TICK 命名空间与 API Key 鉴权；统一错误响应补齐 @TICKok/message@TICK
  字段（@TICKerror@TICK 字段保留，旧前端不受影响）。
- **任务队列**：@TICK/start_conversion@TICK 改为异步入队，新增 @TICK/cancel/<task_id>@TICK。

### 新增

- 质量基线：公式矢量渲染（离线 KaTeX）、代码高亮 12 套主题（浅 6 / 深 6）、
  行号与长行换行、宽表自适应与跨页表头重复、H1 分页开关、页眉页脚 + 页码、
  中文字体回退、5 套排版模板。
- 商业能力：并发上限 + 排队、任务取消、任务持久化与历史页（查看/重跑/删除/批量下载）、
  ZIP / 单文件 / 合并 PDF 下载、水印、自动目录（带页码）、结果汇总 CSV、
  REST API + API Key + 每日额度、同步转换接口、白标配置 @TICKconfig/brand.json@TICK。
- 前端：全新设计系统（中性灰阶 + 单一强调色、明暗主题、三档响应式）、
  模板卡片选择、预览骨架屏、队列进度、结果汇总表、历史任务页、
  统一 toast / 模态框 / 错误码文案、键盘可达与 @TICK:focus-visible@TICK。
- 测试：新增 @TICKtests/test_quality.py@TICK（真实 PDF 文本断言）与 @TICKtests/test_commercial.py@TICK
  （队列/取消/持久化/安全/API/白标），全量 90 个用例。

### 变更

- 错误码体系重构：稳定错误码 + 中文 @TICKsuggestion@TICK，新增 @TICKengine_unavailable@TICK、
  @TICKlibreoffice_missing@TICK、@TICKqueue_full@TICK、@TICKzip_bomb@TICK、@TICKtask_cancelled@TICK、
  @TICKtoo_many_files@TICK 等。
- 安全加固：ZIP 条目数上限、扩展名白名单、上传目录隔离、转换硬超时。
- 配置集中化：所有限制走环境变量，白标走单一 JSON 文件。
- 文档：重写 README，新增后端架构 / 前端设计规范 / API 契约 / 差距清单。

### 移除

- Pandoc @TICK--highlight-style@TICK 代码高亮链路（改用 Pygments，主题可控且深浅分明）。
- Mozilla PDF.js CDN 预览（离线要求，改为浏览器原生 PDF 渲染 + 本地 iframe 页面）。
- XeLaTeX 依赖（Docker 镜像体积显著下降）。

### 迁移说明

- 旧任务目录（无 @TICKtask.json@TICK）仍可通过结果 ZIP 被识别并恢复到历史列表。
- 旧样式字段 @TICKenable_mathjax@TICK 保留兼容（等价于 @TICKenable_math@TICK）；
  @TICKcode_theme@TICK 若为旧 pandoc 主题名，会自动回退到默认 GitHub 主题。

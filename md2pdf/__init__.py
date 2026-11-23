"""md2pdf: 中文「文档 → 高质量 PDF」转换工作台。

架构分层（详见 ai-docs/后端设计/01_后端架构与模块职责.md）：
    config / branding   配置与白标
    errors              统一错误码与异常
    utils / fonts       基础设施
    themes              排版模板体系
    markdown_render     Markdown → HTML（公式 / 代码高亮 / 表格）
    renderer            HTML → PDF（Chromium 主引擎 / WeasyPrint 降级）
    word                Word → PDF（LibreOffice 无头）
    tasks / jobs        任务状态持久化 + 并发队列 + 取消
    routes / api        Web 页面路由 / REST API
    ws                  WebSocket 实时进度
"""
import os

_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_version_file = os.path.join(_root, 'version.py')
__version__ = '3.0.0'
try:  # 兼容 app.py 之外的调用（例如 pip 安装包结构）
    with open(_version_file, 'r', encoding='utf-8') as _f:
        for _line in _f:
            if _line.startswith('__version__'):
                __version__ = _line.split('=', 1)[1].strip().strip('"\'')
                break
except OSError:
    pass

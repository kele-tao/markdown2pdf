"""Word → PDF：LibreOffice 无头转换（保留标题层级 / 表格 / 图片 / 页眉页脚 / 页码 / 字体）。

若系统没有 soffice，返回可操作的中文错误（错误码 libreoffice_missing），
上层会把它降级展示，而不是整任务崩掉。
"""
import logging
import os
import shutil
import subprocess
import tempfile

from .engine import EngineUnavailable, find_soffice
from .errors import AppError, E_LIBREOFFICE_MISSING, suggestion_for

log = logging.getLogger(__name__)

SOFFICE_TIMEOUT = 180


def convert_with_libreoffice(word_path: str, out_path: str, timeout: int = SOFFICE_TIMEOUT) -> None:
    """调用 soffice --headless --convert-to pdf。"""
    soffice = find_soffice()
    if not soffice:
        raise AppError(
            E_LIBREOFFICE_MISSING,
            '未检测到 LibreOffice，无法转换 Word 文档',
            suggestion_for(E_LIBREOFFICE_MISSING),
            status=503,
        )
    if not os.path.isfile(word_path):
        raise AppError('file_not_found', f'文件不存在: {word_path}', '请重新上传', status=404)

    os.makedirs(os.path.dirname(out_path) or '.', exist_ok=True)
    workdir = tempfile.mkdtemp(prefix='md2pdf-lo-')
    user_profile = os.path.join(workdir, 'profile')
    os.makedirs(user_profile, exist_ok=True)
    converted_dir = os.path.join(workdir, 'out')
    os.makedirs(converted_dir, exist_ok=True)

    cmd = [
        soffice, '--headless', '--norestore', '--invisible', '--nolockcheck',
        f'-env:UserInstallation=file:///{user_profile.replace(os.sep, "/")}',
        '--convert-to', 'pdf:writer_pdf_Export',
        '--outdir', converted_dir,
        os.path.abspath(word_path),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        shutil.rmtree(workdir, ignore_errors=True)
        raise AppError('conversion_timeout', f'Word 转换超时（>{timeout}s）',
                       '请拆分文档后重试', status=504) from e

    produced = None
    if os.path.isdir(converted_dir):
        for name in os.listdir(converted_dir):
            if name.lower().endswith('.pdf'):
                produced = os.path.join(converted_dir, name)
                break
    if not produced or not os.path.isfile(produced):
        detail = ((proc.stderr or '') + (proc.stdout or ''))[:400]
        shutil.rmtree(workdir, ignore_errors=True)
        raise AppError(
            'word_convert_failed',
            'LibreOffice 未能生成 PDF',
            f'可能是文档损坏或受密码保护。详情：{detail or "无输出"}',
            status=500,
        )

    shutil.copy2(produced, out_path)
    shutil.rmtree(workdir, ignore_errors=True)


def _convert_with_mammoth(word_path: str, out_path: str, style_options: dict) -> None:
    """无 LibreOffice 时的降级：docx → HTML → Chromium 打印（图片与表格保留，页眉页脚丢失）。"""
    import mammoth
    from .html_doc import build_document
    from .renderer import render_html_to_pdf
    from .themes import resolve_style

    with open(word_path, 'rb') as f:
        result = mammoth.convert_to_html(f)
    style = resolve_style(style_options or {})
    style.setdefault('font_family', '"Microsoft YaHei", "SimSun", serif')
    html_doc = build_document(result.value, style,
                              title=os.path.splitext(os.path.basename(word_path))[0])
    render_html_to_pdf(html_doc, os.path.dirname(os.path.abspath(word_path)), out_path, style)


def convert_word_sync(word_path: str, out_path: str, style_options=None) -> dict:
    """Word → PDF，优先 LibreOffice；不可用时降级 mammoth（仅 .docx）。"""
    style_options = style_options or {}
    if find_soffice():
        convert_with_libreoffice(word_path, out_path)
        return {'engine': 'libreoffice', 'degraded': False}
    if word_path.lower().endswith('.docx'):
        try:
            _convert_with_mammoth(word_path, out_path, style_options)
            return {'engine': 'mammoth', 'degraded': True}
        except Exception as e:
            log.warning('mammoth 降级转换失败: %s', e)
    raise AppError(
        E_LIBREOFFICE_MISSING,
        '未检测到 LibreOffice，无法转换 Word 文档',
        suggestion_for(E_LIBREOFFICE_MISSING),
        status=503,
    )


def word_engine_status() -> dict:
    soffice = find_soffice()
    return {
        'available': bool(soffice),
        'path': soffice or '',
        'fallback': 'mammoth' if not soffice else '',
        'hint': '' if soffice else suggestion_for(E_LIBREOFFICE_MISSING),
    }

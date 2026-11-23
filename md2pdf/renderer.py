"""渲染门面：Markdown / Word → PDF。上层（worker / routes / api）只依赖本模块。"""
import logging
import os
from typing import Optional

from .config import DEFAULT_STYLE
from .engine import (
    EngineUnavailable, engine_status, get_printer, pick_engine, render_html_to_pdf,
)
from .errors import AppError, E_ENGINE_UNAVAILABLE, E_FILE_NOT_FOUND
from .html_doc import build_document
from .markdown_render import build_toc, render_markdown
from .themes import resolve_style
from .utils import preprocess_markdown_images, read_file_with_fallback

log = logging.getLogger(__name__)

__all__ = [
    'render_markdown_to_pdf', 'render_markdown_to_html', 'render_word_to_pdf',
    'get_platform_font', 'engine_status', 'merge_pdfs_with_outline',
]


def render_markdown_to_html(md_path: str, style_options: Optional[dict] = None) -> dict:
    """只生成 HTML（预览 / 调试用）。返回 {html, headings, stats, style}。"""
    if not os.path.isfile(md_path):
        raise AppError(E_FILE_NOT_FOUND, f'文件不存在: {md_path}', '请重新上传文件', status=404)
    style = resolve_style(style_options)
    md_content = read_file_with_fallback(md_path)
    processed = preprocess_markdown_images(md_content, os.path.dirname(md_path))
    body, headings, stats = render_markdown(processed, style)
    toc_html = ''
    if style.get('auto_toc'):
        toc_html = build_toc(headings, style)
    title = os.path.splitext(os.path.basename(md_path))[0]
    html_doc = build_document(body, style, toc_html=toc_html, title=title)
    return {'html': html_doc, 'headings': headings, 'stats': stats, 'style': style,
            'toc_html': toc_html}


def render_markdown_to_pdf(md_path: str, style_options: Optional[dict],
                           out_path: Optional[str] = None,
                           timeout: Optional[float] = None,
                           engine: Optional[str] = None,
                           page_map: Optional[dict] = None) -> bytes:
    """单个 Markdown 文件 → PDF 字节（同时可落盘）。

    page_map: 可选的标题 → 页码映射；不传则内部两趟渲染计算目录页码。
    """
    from .config import PREVIEW_TIMEOUT
    if not os.path.isfile(md_path):
        raise AppError(E_FILE_NOT_FOUND, f'文件不存在: {md_path}', '请重新上传文件', status=404)
    style = resolve_style(style_options)
    md_content = read_file_with_fallback(md_path)
    base_dir = os.path.dirname(os.path.abspath(md_path))
    processed = preprocess_markdown_images(md_content, base_dir)
    body, headings, stats = render_markdown(processed, style)
    toc_html = build_toc(headings, style) if style.get('auto_toc') else ''
    title = os.path.splitext(os.path.basename(md_path))[0]

    chosen = engine or pick_engine()
    degraded = chosen == 'weasyprint'
    # WeasyPrint 不执行 JS：公式渲染不了，所以要显式提示而不是静默产出源码
    html_doc = build_document(body, style, toc_html=toc_html, title=title,
                              for_weasyprint=degraded)
    target = out_path or os.path.join(base_dir, '_md2pdf_tmp.pdf')
    result = render_html_to_pdf(html_doc, base_dir, target,
                                style, timeout=timeout or PREVIEW_TIMEOUT, engine=chosen)

    # 自动目录补页码：先渲染「无目录」版本定位标题页码，再按目录页数偏移重渲染。
    # 因为目录块以分页结束（break-after: page），正文分页不受目录插入影响。
    if style.get('auto_toc') and headings and page_map is None:
        plain_html = build_document(body, style, toc_html='', title=title,
                                    for_weasyprint=False)
        plain_pdf = target + '.plain.pdf'
        try:
            plain_result = render_html_to_pdf(
                plain_html, base_dir, plain_pdf, style,
                timeout=timeout or PREVIEW_TIMEOUT, engine='chromium' if chosen != 'weasyprint' else chosen)
            base_map = toc_page_map(plain_pdf, headings)
            base_pages = plain_result.get('pages') or 0
            final_pages = result.get('pages') or 0
            offset = max(0, final_pages - base_pages)
            if base_map:
                shifted = {k: (v + offset) for k, v in base_map.items()}
                toc_with_pages = build_toc(headings, style, shifted)
                html_doc2 = build_document(body, style, toc_html=toc_with_pages, title=title,
                                           for_weasyprint=False)
                result = render_html_to_pdf(html_doc2, base_dir, target, style,
                                            timeout=timeout or PREVIEW_TIMEOUT, engine=chosen)
                result['toc_pages'] = shifted
        except Exception as e:  # pragma: no cover - 目录页码失败不应阻断转换
            log.warning('自动目录页码计算失败: %s', e)
        finally:
            try:
                if os.path.isfile(plain_pdf):
                    os.remove(plain_pdf)
            except OSError:
                pass

    try:
        with open(target, 'rb') as f:
            pdf_bytes = f.read()
    except OSError as e:
        raise AppError(E_ENGINE_UNAVAILABLE, f'读取渲染结果失败: {e}',
                       '请检查磁盘空间', status=500) from e
    if not out_path:
        try:
            os.remove(target)
        except OSError:
            pass
    return pdf_bytes


def _norm_text(text: str) -> str:
    import re as _re
    return _re.sub(r'\s+', '', text or '')


def _page_texts(pdf_path: str) -> list:
    try:
        from pypdf import PdfReader
        with open(pdf_path, 'rb') as f:
            return [(page.extract_text() or '') for page in PdfReader(f).pages]
    except Exception as e:  # pragma: no cover
        log.warning('读取 PDF 文本失败: %s', e)
        return []


def toc_page_map(pdf_path: str, headings: list) -> dict:
    """在「无目录」版本 PDF 中定位每个标题所在页码。"""
    pages = _page_texts(pdf_path)
    if not pages:
        return {}
    norm_pages = [_norm_text(page) for page in pages]
    out = {}
    search_from = 0
    for h in headings:
        key = _norm_text(h.get('text'))
        if not key:
            continue
        for idx in range(search_from, len(norm_pages)):
            if key in norm_pages[idx]:
                out[h.get('id') or h.get('text')] = idx + 1
                search_from = idx
                break
    return out


def get_platform_font() -> str:
    """当前平台推荐中文字体（Word 转换用）。"""
    import platform
    from .config import FALLBACK_FONT, PLATFORM_FONTS
    return PLATFORM_FONTS.get(platform.system(), FALLBACK_FONT)


def render_word_to_pdf(word_path: str, out_path: str,
                       style_options: Optional[dict] = None) -> None:
    """Word → PDF（委托 word 模块，保持旧函数签名）。"""
    from .word import convert_word_sync
    convert_word_sync(word_path, out_path, style_options)


def merge_pdfs_with_outline(pdf_paths, out_path: str, bookmarks=None) -> int:
    """合并 PDF 并写入书签（合并结果自带目录）。"""
    from pypdf import PdfReader
    try:
        from pypdf import PdfWriter
    except ImportError:  # pragma: no cover
        PdfWriter = None
    os.makedirs(os.path.dirname(out_path) or '.', exist_ok=True)
    writer = PdfWriter() if PdfWriter is not None else None
    start_page = 0
    for idx, path in enumerate(pdf_paths):
        if not os.path.isfile(path):
            continue
        try:
            with open(path, 'rb') as f:
                reader = PdfReader(f)
                if writer is not None:
                    writer.append(reader)
                label = ''
                if bookmarks and idx < len(bookmarks):
                    label = bookmarks[idx]
                label = label or os.path.splitext(os.path.basename(path))[0]
                if writer is not None:
                    writer.add_outline_item(label, start_page)
                start_page += len(reader.pages)
        except Exception as e:  # pragma: no cover - 坏 PDF
            log.warning('合并时跳过 %s: %s', path, e)
    with open(out_path, 'wb') as f:
        if writer is not None:
            writer.write(f)
        else:  # pragma: no cover
            for path in pdf_paths:
                if os.path.isfile(path):
                    with open(path, 'rb') as src:
                        f.write(src.read())
    return _count_pages(out_path)


def _count_pages(path: str) -> int:
    try:
        from pypdf import PdfReader
        with open(path, 'rb') as f:
            return len(PdfReader(f).pages)
    except Exception:
        return 0


def warmup() -> None:
    """服务启动时预热 Chromium（不阻塞主流程，失败只记日志）。"""
    try:
        if pick_engine() == 'chromium':
            get_printer().ensure_started()
    except Exception as e:  # pragma: no cover
        log.warning('Chromium 预热失败: %s', e)

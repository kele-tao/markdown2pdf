"""后台转换线程：扫描源目录、逐文件转换、汇总、打包。"""
import logging
import os
import pathlib
import re
import signal
import subprocess
import threading
import zipfile

from pypdf import PdfReader

from .config import ALLOWED_MD_EXTS, ALLOWED_WORD_EXTS, CONVERSION_TIMEOUT
from .errors import AppError
from .renderer import render_markdown_to_pdf, render_word_to_pdf
from .tasks import get, result_dir, source_dir, update
from .utils import create_zip_with_utf8, find_files

log = logging.getLogger(__name__)


# Pandoc 常见错误码 → 友好错误码映射
# 优先于关键词匹配
PANDOC_ERROR_PATTERNS = [
    (re.compile(r'pandoc:.*not found|executable.*pandoc', re.I), 'pandoc_missing'),
    (re.compile(r'xelatex.*not found|file `xelatex\' not found', re.I), 'xelatex_missing'),
    (re.compile(r'undefined control sequence|emergency stop|missing \$ inserted', re.I), 'latex_error'),
    (re.compile(r'could not find font|font .* not found', re.I), 'font_missing'),
    (re.compile(r'Yaml.*exception|yaml.*parse', re.I), 'yaml_error'),
    (re.compile(r'UnicodeDecodeError|encoding|decode', re.I), 'encoding_error'),
    (re.compile(r'Permission.*denied|access.*denied', re.I), 'permission_error'),
    (re.compile(r'No space left|disk full', re.I), 'disk_full'),
    (re.compile(r'timeout|timed out', re.I), 'timeout'),
]


def _classify_failure(exc: Exception) -> str:
    """把单文件转换失败分类成错误码。优先用 pandoc 错误识别，兜底关键词。"""
    msg = str(exc)

    for pattern, code in PANDOC_ERROR_PATTERNS:
        if pattern.search(msg):
            return code

    if isinstance(exc, FileNotFoundError):
        return 'file_not_found'
    if isinstance(exc, PermissionError):
        return 'permission_error'
    if isinstance(exc, UnicodeDecodeError):
        return 'encoding_error'
    if isinstance(exc, MemoryError):
        return 'out_of_memory'

    return 'render_error'


def _safe_to_url_path(rel: str) -> str:
    """统一用 / 作为 URL 分隔符（跨平台）。"""
    return rel.replace(os.sep, '/')


def _pdf_page_count(path: str):
    try:
        with open(path, 'rb') as f:
            return len(PdfReader(f).pages)
    except Exception:
        return None


def run_conversion(task_id: str, style_options: dict) -> None:
    """主转换流程（在新线程中跑）。"""
    info = get(task_id)
    if not info:
        log.warning('Task %s not found, aborting', task_id)
        return
    mode = info['mode']
    src = source_dir(task_id)
    res = result_dir(task_id)
    if not src or not res:
        update(task_id, state='FAILURE', error='任务目录不存在或已被清理',
               error_code='internal_error', suggestion='请重新上传文件')
        return

    extensions = tuple(ALLOWED_WORD_EXTS) if mode == 'word' else tuple(ALLOWED_MD_EXTS)
    update(task_id, state='PROGRESS', progress=5, log=f"扫描源目录，查找 {extensions} 文件...")

    try:
        all_files = sorted(set(find_files(src, extensions)))
    except Exception as e:
        log.error('scan failed: %s', e)
        update(task_id, state='FAILURE', error=f'扫描源目录失败: {e}',
               error_code='internal_error', suggestion='请重新上传文件')
        return

    if not all_files:
        update(task_id, state='FAILURE',
               error=f'未找到 {", ".join(sorted(extensions))} 类型的文件',
               error_code='no_matching_files',
               suggestion='请确认上传的 ZIP / 文件夹中包含目标文件')
        return

    total = len(all_files)
    update(task_id, state='PROGRESS', progress=10, log=f"共找到 {total} 个文件，开始转换...")

    result_files = []
    success_count = 0
    fail_count = 0

    for i, file_path in enumerate(all_files):
        rel = os.path.relpath(file_path, src)
        progress = 10 + int((i / total) * 80)
        update(task_id, progress=progress, log=f"({i+1}/{total}) 处理: {rel}")

        url_rel = _safe_to_url_path(os.path.splitext(rel)[0] + '.pdf')
        pdf_abs = os.path.join(res, os.path.splitext(rel)[0] + '.pdf')

        try:
            os.makedirs(os.path.dirname(pdf_abs), exist_ok=True)
            if mode == 'markdown':
                render_markdown_to_pdf(file_path, style_options or {}, out_path=pdf_abs)
            else:
                render_word_to_pdf(file_path, pdf_abs)
        except Exception as e:
            err_code = _classify_failure(e)
            log.warning('Failed %s: %s [%s]', rel, e, err_code)
            update(task_id, log=f"⚠ 跳过 {rel}: {str(e)[:120]}")
            result_files.append({
                'name': rel,
                'status': 'failed',
                'pages': None,
                'error_code': err_code,
                'error': str(e)[:200],
                'url': None,
                'preview_url': None,
                'size': 0,
            })
            fail_count += 1
            continue

        pages = _pdf_page_count(pdf_abs)
        try:
            size = os.path.getsize(pdf_abs)
        except OSError:
            size = 0
        result_files.append({
            'name': rel,
            'status': 'success',
            'pages': pages,
            'error_code': None,
            'error': None,
            'url': f'/download/{task_id}/file/{url_rel}',
            'preview_url': f'/preview_result/{task_id}/{url_rel}',
            'size': size,
        })
        success_count += 1

    # 汇总报告
    if result_files:
        update(task_id, progress=95, log="生成汇总报告...")
        try:
            import pandas as pd
            rows = []
            for f in result_files:
                rows.append({
                    '文件名': pathlib.Path(f['name']).stem,
                    '状态': '成功' if f['status'] == 'success' else '失败',
                    '页数': f.get('pages') if f.get('pages') is not None else '-',
                    '大小(KB)': round(f.get('size', 0) / 1024, 1) if f.get('size') else '-',
                    '错误': f.get('error_code', '') if f['status'] == 'failed' else '',
                })
            csv_path = os.path.join(res, "转换结果汇总.csv")
            pd.DataFrame(rows).to_csv(csv_path, index=False, encoding='utf_8_sig')
        except Exception as e:
            log.warning('CSV report failed: %s', e)
            update(task_id, log=f"⚠ 生成汇总报告失败: {e}")

    # 可选：合并所有成功 PDF 为一个
    if (style_options or {}).get('merge_into_single') and success_count > 1:
        update(task_id, progress=96, log="合并 PDF...")
        try:
            from .utils import merge_pdfs
            successful_pdfs = [
                os.path.join(res, pathlib.Path(f['name']).stem + '.pdf')
                for f in result_files if f['status'] == 'success'
                and os.path.isfile(os.path.join(res, pathlib.Path(f['name']).stem + '.pdf'))
            ]
            if len(successful_pdfs) > 1:
                merged_path = os.path.join(res, '合并结果.pdf')
                merge_pdfs(successful_pdfs, merged_path)
                update(task_id, log="✅ 已合并所有成功文件为 合并结果.pdf")
        except Exception as e:
            log.warning('Merge failed: %s', e)
            update(task_id, log=f"⚠ 合并 PDF 失败: {e}")

    # 打包
    update(task_id, progress=98, log="打包结果...")
    td = source_dir(task_id)
    if not td:
        update(task_id, state='FAILURE', error='任务目录在转换过程中丢失',
               error_code='internal_error', result_files=result_files)
        return
    task_dir = os.path.dirname(td)  # .../<task_id>
    zip_name = f"converted_{task_id[:8]}.zip"
    zip_path = os.path.join(task_dir, zip_name)
    try:
        # 用 UTF-8 文件名打包（避免 Windows 工具解压中文乱码）
        create_zip_with_utf8(res, zip_path)
    except Exception as e:
        log.error('Zip failed: %s', e)
        update(task_id, state='FAILURE', error=f'打包结果失败: {e}',
               error_code='disk_full' if 'space' in str(e).lower() else 'internal_error',
               suggestion='请检查磁盘空间' if 'space' in str(e).lower() else '请重试或联系管理员',
               result_files=result_files)
        return

    if success_count == 0:
        update(task_id, state='FAILURE',
               error=f'全部 {total} 个文件转换失败',
               error_code='all_failed',
               suggestion='查看上方日志了解每个文件的失败原因',
               result_files=result_files)
        return

    summary = f"成功 {success_count} 个"
    if fail_count:
        summary += f"，失败 {fail_count} 个"
    update(task_id, state='SUCCESS', progress=100,
           log=f"🎉 任务完成：{summary}。",
           result_url=f"/download/{task_id}",
           result_files=result_files)


class ConversionTimeout(Exception):
    pass


def start_conversion_with_timeout(task_id: str, style_options: dict, timeout: int) -> None:
    """带超时的转换启动器。

    实际做法：在子线程中跑，主线程用 Event.wait 等 timeout。
    超时后**仍然标记 FAILURE**，但**不强制 kill 子线程**（Python 没有安全的跨线程 kill）。
    后续会通过 TTL 清理把残留任务目录清掉。
    """
    done = threading.Event()
    error_holder: list = []

    def _wrap():
        try:
            run_conversion(task_id, style_options)
        except ConversionTimeout:
            error_holder.append(ConversionTimeout('timeout'))
        except Exception as e:
            log.exception('Worker thread crashed')
            error_holder.append(e)
            update(task_id, state='FAILURE', error=f'转换异常: {e}',
                   error_code='internal_error', suggestion='请重试或联系管理员')
        finally:
            done.set()

    t = threading.Thread(target=_wrap, daemon=True, name=f'convert-{task_id[:8]}')
    t.start()

    # 阻塞等 done，超时后立即标 FAILURE（但子线程可能还在跑 → 用 TTL 清理兜底）
    if not done.wait(timeout=timeout):
        log.warning('Task %s timed out after %ds', task_id, timeout)
        update(task_id, state='FAILURE',
               error=f'转换超时（>{timeout}s），已终止',
               error_code='conversion_timeout',
               suggestion='文件可能太大或太复杂，可尝试：拆分文件、减少图片、降低样式复杂度')


"""后台转换 worker：扫描源目录 → 逐文件转换 → 汇总 → 合并 → 打包。

被 jobs.JobQueue 的工作线程调用；通过 jobs.is_cancelled() 在安全检查点中止。
"""
import csv
import logging
import os
import pathlib
import re
import time
from typing import Optional


from . import jobs, tasks
from .config import (
    ALLOWED_MD_EXTS, ALLOWED_WORD_EXTS, CONVERSION_TIMEOUT, MAX_FILE_COUNT,
)
from .errors import AppError, suggestion_for
from .merge import merge_pdfs
from .renderer import render_markdown_to_pdf
from .utils import create_zip_with_utf8, find_files
from .word import convert_word_sync

log = logging.getLogger(__name__)


# 各类底层错误 → 稳定错误码（优先于关键词匹配）
ERROR_PATTERNS = [
    (re.compile(r'pandoc:.*not found|executable.*pandoc', re.I), 'pandoc_missing'),
    (re.compile(r'xelatex.*not found|file .xelatex. not found', re.I), 'xelatex_missing'),
    (re.compile(r'undefined control sequence|emergency stop|missing \$ inserted', re.I), 'latex_error'),
    (re.compile(r'could not find font|font .* not found', re.I), 'font_missing'),
    (re.compile(r'Yaml.*exception|yaml.*parse', re.I), 'yaml_error'),
    (re.compile(r'UnicodeDecodeError|encoding|decode', re.I), 'encoding_error'),
    (re.compile(r'Permission.*denied|access.*denied', re.I), 'permission_error'),
    (re.compile(r'No space left|disk full', re.I), 'disk_full'),
    (re.compile(r'timeout|timed out', re.I), 'conversion_timeout'),
    (re.compile(r'soffice|libreoffice', re.I), 'libreoffice_missing'),
    (re.compile(r'chromium|playwright|browser.*closed', re.I), 'engine_unavailable'),
]


def _classify_failure(exc: Exception) -> str:
    """把单文件转换失败分类成稳定错误码。"""
    if isinstance(exc, AppError):
        return exc.code
    msg = str(exc)
    for pattern, code in ERROR_PATTERNS:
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


def _pdf_page_count(path: str) -> Optional[int]:
    try:
        from pypdf import PdfReader
        with open(path, 'rb') as f:
            return len(PdfReader(f).pages)
    except Exception:
        return None


def _check_cancel(task_id: str) -> None:
    if jobs.is_cancelled(task_id):
        raise jobs.Cancelled()


def _rel(p: str, base: str) -> str:
    return os.path.relpath(p, base)


def run_conversion(task_id: str, style_options: dict) -> None:
    """主转换流程（在队列工作线程中跑）。"""
    info = tasks.get(task_id)
    if not info:
        log.warning('Task %s not found, aborting', task_id)
        return
    mode = info.get('mode') or 'markdown'
    src = tasks.source_dir(task_id)
    res = tasks.result_dir(task_id)
    if not src or not res:
        tasks.update(task_id, state=tasks.STATE_FAILURE, error='任务目录不存在或已被清理',
                     error_code='internal_error', suggestion='请重新上传文件')
        return

    started = time.time()
    style_options = dict(style_options or {})
    tasks.update(task_id, state=tasks.STATE_RUNNING, progress=5,
                 style_options=style_options, log='开始转换…')
    extensions = tuple(ALLOWED_WORD_EXTS) if mode == 'word' else tuple(ALLOWED_MD_EXTS)

    try:
        all_files = sorted(set(find_files(src, extensions)))
    except Exception as e:
        log.error('scan failed: %s', e)
        tasks.update(task_id, state=tasks.STATE_FAILURE, error=f'扫描源目录失败: {e}',
                     error_code='internal_error', suggestion='请重新上传文件')
        return

    if not all_files:
        tasks.update(task_id, state=tasks.STATE_FAILURE,
                     error=f'未找到 {", ".join(sorted(extensions))} 类型的文件',
                     error_code='no_matching_files',
                     suggestion='请确认上传的 ZIP / 文件夹中包含目标文件')
        return

    total = len(all_files)
    tasks.update(task_id, source_count=total,
                 log=f'共找到 {total} 个文件，开始转换（引擎：{_engine_label()}）')

    result_files = []
    success = 0
    failed = 0
    total_pages = 0
    used_engines = set()

    for i, file_path in enumerate(all_files):
        if i >= MAX_FILE_COUNT:
            tasks.update(task_id, log=f'⚠ 文件数超过上限 {MAX_FILE_COUNT}，其余跳过（可调高 MD2PDF_MAX_FILE_COUNT）')
            break
        try:
            _check_cancel(task_id)
        except jobs.Cancelled:
            _finish_cancelled(task_id, result_files)
            return

        rel = _rel(file_path, src)
        tasks.update(task_id, progress=10 + int((i / total) * 78), persist_now=False,
                     log=f'({i + 1}/{total}) 处理: {rel}')

        pdf_abs = os.path.join(res, os.path.splitext(rel)[0] + '.pdf')
        url_rel = _safe_to_url_path(os.path.splitext(rel)[0] + '.pdf')
        try:
            os.makedirs(os.path.dirname(pdf_abs), exist_ok=True)
            if mode == 'markdown':
                render_markdown_to_pdf(file_path, style_options, out_path=pdf_abs,
                                       timeout=CONVERSION_TIMEOUT)
                used_engines.add('chromium')
            else:
                meta = convert_word_sync(file_path, pdf_abs, style_options)
                used_engines.add(meta.get('engine', 'libreoffice'))
        except jobs.Cancelled:
            _finish_cancelled(task_id, result_files)
            return
        except Exception as e:
            err_code = _classify_failure(e)
            log.warning('Failed %s: %s [%s]', rel, e, err_code)
            tasks.update(task_id, persist_now=False,
                         log=f'⚠ 跳过 {rel}: {str(e)[:160]}')
            result_files.append({
                'name': rel, 'status': 'failed', 'pages': None,
                'error_code': err_code, 'error': str(e)[:300],
                'suggestion': suggestion_for(err_code),
                'url': None, 'preview_url': None, 'size': 0,
            })
            failed += 1
            continue

        pages = _pdf_page_count(pdf_abs) or 0
        total_pages += pages
        try:
            size = os.path.getsize(pdf_abs)
        except OSError:
            size = 0
        result_files.append({
            'name': rel, 'status': 'success', 'pages': pages,
            'error_code': None, 'error': None, 'suggestion': '',
            'url': f'/download/{task_id}/file/{url_rel}',
            'preview_url': f'/preview_result/{task_id}/{url_rel}',
            'size': size,
        })
        success += 1

    # ---------- 汇总报告 ----------
    if result_files:
        tasks.update(task_id, progress=93, log='生成汇总报告…', persist_now=False)
        _write_summary_csv(res, result_files, mode)

    # ---------- 合并 ----------
    merged_path = None
    if style_options.get('merge_into_single') and success > 1:
        try:
            _check_cancel(task_id)
        except jobs.Cancelled:
            _finish_cancelled(task_id, result_files)
            return
        tasks.update(task_id, progress=95, log='合并 PDF 为单个文件…', persist_now=False)
        try:
            successful = [
                os.path.join(res, os.path.splitext(f['name'])[0] + '.pdf')
                for f in result_files if f['status'] == 'success'
            ]
            successful = [p for p in successful if os.path.isfile(p)]
            if len(successful) > 1:
                merged_path = os.path.join(res, '合并结果.pdf')
                merge_pdfs(successful, merged_path,
                           bookmarks=[os.path.splitext(os.path.basename(p))[0] for p in successful])
                pages = _pdf_page_count(merged_path) or 0
                result_files.append({
                    'name': '合并结果.pdf', 'status': 'success', 'pages': pages,
                    'error_code': None, 'error': None, 'suggestion': '',
                    'url': f'/download/{task_id}/file/合并结果.pdf',
                    'preview_url': f'/preview_result/{task_id}/合并结果.pdf',
                    'size': os.path.getsize(merged_path), 'merged': True,
                })
                tasks.update(task_id, log=f'✅ 已合并 {len(successful)} 个文件（共 {pages} 页）',
                             persist_now=False)
        except Exception as e:
            log.warning('Merge failed: %s', e)
            tasks.update(task_id, log=f'⚠ 合并 PDF 失败: {e}', persist_now=False)

    # ---------- 打包 ----------
    tasks.update(task_id, progress=98, log='打包结果…', persist_now=False)
    td = tasks.task_dir(task_id)
    if not td:
        tasks.update(task_id, state=tasks.STATE_FAILURE, error='任务目录在转换过程中丢失',
                     error_code='internal_error', result_files=result_files)
        return
    zip_name = f'converted_{task_id[:8]}.zip'
    zip_full = os.path.join(td, zip_name)
    try:
        create_zip_with_utf8(res, zip_full)
    except Exception as e:
        log.error('Zip failed: %s', e)
        tasks.update(task_id, state=tasks.STATE_FAILURE, error=f'打包结果失败: {e}',
                     error_code='disk_full' if 'space' in str(e).lower() else 'internal_error',
                     suggestion='请检查磁盘空间' if 'space' in str(e).lower() else '请重试或联系管理员',
                     result_files=result_files)
        return

    duration = round(time.time() - started, 2)
    if success == 0:
        first_err = next((f for f in result_files if f['status'] == 'failed'), {})
        tasks.update(
            task_id, state=tasks.STATE_FAILURE,
            error=f'全部 {total} 个文件转换失败',
            error_code=first_err.get('error_code') or 'all_failed',
            suggestion=first_err.get('suggestion') or suggestion_for('all_failed',
                                                                     '查看上方日志了解每个文件的失败原因'),
            result_files=result_files, duration=duration, fail_count=failed,
            success_count=0, total_pages=0,
        )
        return

    summary = f'成功 {success} 个'
    if failed:
        summary += f'，失败 {failed} 个'
    tasks.update(
        task_id, state=tasks.STATE_SUCCESS, progress=100,
        log=f'🎉 任务完成：{summary}，共 {total_pages} 页，耗时 {duration}s。',
        result_url=f'/download/{task_id}', result_files=result_files,
        duration=duration, total_pages=total_pages, success_count=success,
        fail_count=failed, engine=','.join(sorted(used_engines)) or 'chromium',
    )


def _engine_label() -> str:
    try:
        from .engine import pick_engine
        return {'chromium': 'Chromium 无头浏览器', 'weasyprint': 'WeasyPrint（降级）'}.get(
            pick_engine(), '未检测到')
    except Exception:
        return '未知'


def _finish_cancelled(task_id: str, result_files) -> None:
    tasks.update(task_id, state=tasks.STATE_CANCELLED, error='任务已取消',
                 error_code='task_cancelled',
                 suggestion=suggestion_for('task_cancelled'),
                 log='⏹ 任务已取消，转换进程已中止',
                 result_files=result_files)


def _write_summary_csv(res_dir: str, result_files: list, mode: str) -> None:
    """转换结果汇总表（CSV，UTF-8 BOM 便于 Excel 打开）。"""
    path = os.path.join(res_dir, '转换结果汇总.csv')
    try:
        with open(path, 'w', encoding='utf-8-sig', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['文件名', '状态', '页数', '大小(KB)', '错误码', '错误信息', '建议'])
            for item in result_files:
                writer.writerow([
                    pathlib.Path(item['name']).stem,
                    '成功' if item['status'] == 'success' else '失败',
                    item.get('pages') if item.get('pages') is not None else '-',
                    round(item.get('size', 0) / 1024, 1) if item.get('size') else '-',
                    item.get('error_code') or '',
                    (item.get('error') or '')[:200],
                    item.get('suggestion') or '',
                ])
    except OSError as e:
        log.warning('写入汇总 CSV 失败: %s', e)


def start_conversion_with_timeout(task_id: str, style_options: dict, timeout: int) -> None:
    """兼容旧接口：提交到队列（硬超时由队列 + 引擎内部超时共同保证）。"""
    jobs.submit(task_id, style_options)

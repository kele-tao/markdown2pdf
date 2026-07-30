"""Flask 路由层。"""
import logging
import os

from flask import (
    Blueprint, Response, current_app, jsonify, render_template,
    request, send_from_directory,
)

from . import tasks
from .config import (
    ALLOWED_MD_EXTS, ALLOWED_WORD_EXTS, ALLOWED_ZIP_EXTS,
    CONVERSION_TIMEOUT, MAX_UPLOAD_MB,
)
from .errors import (
    E_EMPTY_ZIP, E_INVALID_ZIP, E_NO_FILES, E_NO_MATCHING_FILES,
    E_PATH_TRAVERSAL, E_TASK_INVALID_STATE, E_TASK_NOT_FOUND,
    AppError, classify_exception,
)
from .fonts import detect_available_fonts
from .renderer import render_markdown_to_pdf
from .utils import is_within, unzip_with_encoding_fix
from .worker import start_conversion_with_timeout

log = logging.getLogger(__name__)
bp = Blueprint('main', __name__)


def err_response(app_error: AppError):
    return jsonify(app_error.to_dict()), app_error.status


@bp.route('/')
def index():
    available_fonts = detect_available_fonts()
    return render_template('index.html',
                           max_upload_mb=MAX_UPLOAD_MB,
                           available_fonts=available_fonts)


@bp.route('/healthz')
def healthz():
    return jsonify(status='ok', version='2.0.0')


@bp.route('/sample/<name>')
def sample(name: str):
    import pathlib
    safe = pathlib.Path(name).name  # 防 ../
    if safe != name:
        return err_response(AppError(E_PATH_TRAVERSAL, '非法文件名', status=400))
    sample_dir = os.path.join(current_app.root_path, 'samples')
    full = os.path.join(sample_dir, safe)
    if not os.path.isfile(full) or not is_within(sample_dir, full):
        return err_response(AppError('sample_not_found', '示例文件不存在', status=404))
    return send_from_directory(sample_dir, safe, as_attachment=True)


@bp.route('/prepare_upload', methods=['POST'])
def prepare_upload():
    mode = request.form.get('mode')
    upload_type = request.form.get('upload_type')

    if mode not in ('markdown', 'word'):
        return err_response(AppError('invalid_mode', f'不支持的模式: {mode}',
                                     '请选择 Markdown 或 Word', status=400))
    if upload_type not in ('zip', 'folder'):
        return err_response(AppError('invalid_upload_type', f'不支持的上传类型: {upload_type}',
                                     '请选择 ZIP 或 文件夹', status=400))

    task_id = tasks.create(mode)

    try:
        if upload_type == 'folder':
            files = request.files.getlist('files[]')
            if not files:
                raise AppError(E_NO_FILES, '未选择任何文件', '请先选择要转换的文件夹')

            allowed = ALLOWED_MD_EXTS if mode == 'markdown' else ALLOWED_WORD_EXTS
            kept, skipped = 0, 0
            src_dir = tasks.source_dir(task_id)
            if not src_dir:
                raise AppError('internal_error', '任务目录创建失败', status=500)
            for f in files:
                rel = f.filename or ''
                if not rel:
                    continue
                if not rel.lower().endswith(tuple(allowed)):
                    skipped += 1
                    continue
                norm = os.path.normpath(rel)
                if '..' in norm.split(os.sep) or os.path.isabs(norm):
                    continue
                dest = os.path.join(src_dir, norm)
                if not is_within(src_dir, dest):
                    continue
                try:
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    f.save(dest)
                    kept += 1
                except Exception as e:
                    log.warning('Save failed for %s: %s', rel, e)
                    continue

            if kept == 0:
                raise AppError(
                    E_NO_MATCHING_FILES,
                    f'没有可处理的 {", ".join(sorted(allowed))} 文件',
                    f'已跳过 {skipped} 个非目标文件。请确认文件夹中包含对应类型的文件。',
                )
        else:
            f = request.files.get('zipfile')
            if not f or not f.filename:
                raise AppError(E_NO_FILES, '请上传 ZIP 文件')
            if not f.filename.lower().endswith(tuple(ALLOWED_ZIP_EXTS)):
                raise AppError(E_INVALID_ZIP, '仅支持 .zip 格式', '请压缩为 ZIP 后再上传')

            zip_path = os.path.join(os.path.dirname(tasks.source_dir(task_id) or ''), 'source.zip')
            try:
                f.save(zip_path)
            except Exception as e:
                raise AppError(E_INVALID_ZIP, f'保存 ZIP 失败: {e}',
                               '文件可能过大或磁盘已满') from e
            src_dir = tasks.source_dir(task_id)
            if not src_dir:
                raise AppError('internal_error', '任务目录创建失败', status=500)
            try:
                unzip_with_encoding_fix(zip_path, src_dir)
            except zipfile.BadZipFile:
                raise AppError(E_INVALID_ZIP, 'ZIP 文件已损坏',
                               '请用其他解压软件重新压缩后上传') from None
            except Exception as e:
                raise AppError(E_INVALID_ZIP, f'ZIP 解压失败: {e}',
                               '文件可能已损坏，或使用了不受支持的压缩格式') from e
    except AppError:
        raise
    except Exception as e:
        raise classify_exception(e) from e

    # 找可预览的 md 文件
    preview_files = _find_preview_files(task_id, mode)

    if not preview_files and mode == 'markdown':
        tasks.update(task_id, state='EMPTY')
        return jsonify(task_id=task_id, preview_files=[],
                       warning='uploaded_but_no_md')

    tasks.update(task_id, state='READY')
    return jsonify(task_id=task_id, preview_files=preview_files)


def _find_preview_files(task_id: str, mode: str) -> list:
    """扫源目录找可预览的 .md 文件，返回相对路径列表。"""
    if mode != 'markdown':
        return []
    src_dir = tasks.source_dir(task_id)
    if not src_dir or not os.path.isdir(src_dir):
        return []
    out = []
    for dp, _, fn in os.walk(src_dir):
        if '__MACOSX' in dp.split(os.sep):
            continue
        for name in sorted(fn):
            if name.startswith('._'):
                continue
            if name.lower().endswith(tuple(ALLOWED_MD_EXTS)):
                full = os.path.join(dp, name)
                rel = os.path.relpath(full, src_dir).replace(os.sep, '/')
                out.append(rel)
    return out


@bp.route('/append_files/<task_id>', methods=['POST'])
def append_files(task_id: str):
    """向已有任务追加文件（不重置 task_id）。"""
    info = tasks.get(task_id)
    if not info:
        raise AppError(E_TASK_NOT_FOUND, '任务不存在或已过期', status=404)
    src_dir = tasks.source_dir(task_id)
    if not src_dir:
        raise AppError(E_TASK_NOT_FOUND, '任务目录已丢失', '请重新上传文件', status=404)

    mode = info.get('mode', 'markdown')
    upload_type = request.form.get('upload_type', 'zip')

    if upload_type not in ('zip', 'folder'):
        raise AppError('invalid_upload_type', '不支持的上传类型')

    added = 0
    try:
        if upload_type == 'folder':
            files = request.files.getlist('files[]')
            allowed = ALLOWED_MD_EXTS if mode == 'markdown' else ALLOWED_WORD_EXTS
            for f in files:
                rel = f.filename or ''
                if not rel or not rel.lower().endswith(tuple(allowed)):
                    continue
                norm = os.path.normpath(rel)
                if '..' in norm.split(os.sep) or os.path.isabs(norm):
                    continue
                dest = os.path.join(src_dir, norm.replace('/', os.sep))
                if not is_within(src_dir, dest):
                    continue
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                f.save(dest)
                added += 1
        else:
            f = request.files.get('zipfile')
            if not f or not f.filename or not f.filename.lower().endswith('.zip'):
                raise AppError(E_INVALID_ZIP, '需要 .zip 文件')
            zip_path = os.path.join(os.path.dirname(src_dir), 'append_source.zip')
            f.save(zip_path)
            unzip_with_encoding_fix(zip_path, src_dir)
            # 数新加的文件
            added = len([n for n in os.listdir(src_dir) if not n.startswith('.')])
    except AppError:
        raise
    except Exception as e:
        raise classify_exception(e) from e

    preview_files = _find_preview_files(task_id, mode)
    # 如果之前状态是 READY/EMPTY，保持
    return jsonify(task_id=task_id, preview_files=preview_files, added=added)


@bp.route('/start_conversion', methods=['POST'])
def start_conversion():
    data = request.get_json(silent=True) or {}
    task_id = data.get('task_id')
    style_options = data.get('style_options') or {}

    if not task_id or not isinstance(task_id, str):
        raise AppError(E_TASK_NOT_FOUND, '无效的任务 ID', status=404)

    info = tasks.get(task_id)
    if not info:
        raise AppError(E_TASK_NOT_FOUND, '任务不存在或已过期',
                       '请重新上传文件', status=404)
    # 检查任务目录还活着
    if not tasks.source_dir(task_id):
        raise AppError(E_TASK_NOT_FOUND, '任务目录已丢失',
                       '请重新上传文件', status=404)

    # 只允许从 READY/EMPTY/FAILURE 状态重试
    state = info.get('state')
    if state not in ('READY', 'EMPTY', 'FAILURE'):
        raise AppError(E_TASK_INVALID_STATE,
                       f'当前状态 "{state}" 不能开始转换',
                       '请等待当前任务完成或重置后重试', status=409)

    tasks.update(task_id, state='QUEUED', progress=0, log="已加入转换队列")
    start_conversion_with_timeout(task_id, style_options, CONVERSION_TIMEOUT)
    return jsonify(task_id=task_id, message='转换已开始')


@bp.route('/preview', methods=['POST'])
def preview_pdf():
    data = request.get_json(silent=True) or {}
    task_id = data.get('task_id')
    style_options = data.get('style_options') or {}
    rel = data.get('preview_file')

    if not task_id or not isinstance(task_id, str):
        raise AppError('missing_param', '请求参数缺失')
    if not rel or not isinstance(rel, str):
        raise AppError('missing_param', '未指定预览文件')

    src_dir = tasks.source_dir(task_id)
    if not src_dir:
        raise AppError(E_TASK_NOT_FOUND, '任务已过期',
                       '请重新上传文件', status=404)

    abs_path = os.path.normpath(os.path.join(src_dir, rel))
    if not is_within(src_dir, abs_path):
        raise AppError(E_PATH_TRAVERSAL, '检测到非法的文件路径', status=403)
    if not os.path.isfile(abs_path):
        raise AppError('file_not_found', '预览文件不存在',
                       '文件可能在转换中被删除，请重新上传', status=404)

    try:
        pdf_bytes = render_markdown_to_pdf(abs_path, style_options)
        return Response(pdf_bytes, mimetype='application/pdf')
    except AppError:
        raise
    except Exception as e:
        app_err = classify_exception(e)
        log.warning('Preview failed for %s: %s', rel, e)
        return Response(
            f'预览失败：{app_err.message}\n建议：{app_err.suggestion}',
            status=app_err.status, mimetype='text/plain',
        )


@bp.route('/status/<task_id>')
def status(task_id: str):
    logs = tasks.get_and_clear_logs(task_id)
    info = tasks.get(task_id) or {}
    return jsonify(
        state=info.get('state', 'UNKNOWN'),
        progress=info.get('progress', 0),
        logs=logs,
        error=info.get('error'),
        error_code=info.get('error_code'),
        suggestion=info.get('suggestion'),
        result_url=info.get('result_url'),
        result_files=info.get('result_files', []),
    )


@bp.route('/download/<task_id>')
def download_zip(task_id: str):
    td = tasks.task_dir(task_id)
    if not td:
        return Response('任务不存在或目录已清理', status=404, mimetype='text/plain')
    info = tasks.get(task_id) or {}
    if info.get('state') != 'SUCCESS':
        return Response('任务未完成', status=409, mimetype='text/plain')
    zip_name = f"converted_{task_id[:8]}.zip"
    zip_full = os.path.join(td, zip_name)
    if not os.path.isfile(zip_full):
        return Response('结果文件不存在或已过期', status=404, mimetype='text/plain')
    return send_from_directory(td, zip_name, as_attachment=True)


@bp.route('/download/<task_id>/csv')
def download_csv(task_id: str):
    """独立下载汇总 CSV。"""
    res = tasks.result_dir(task_id)
    if not res:
        return Response('任务不存在', status=404, mimetype='text/plain')
    csv_path = os.path.join(res, '转换结果汇总.csv')
    if not os.path.isfile(csv_path):
        return Response('汇总报告不存在', status=404, mimetype='text/plain')
    return send_from_directory(res, '转换结果汇总.csv', as_attachment=True,
                               download_name=f'results_{task_id[:8]}.csv')


@bp.route('/download/<task_id>/file/<path:rel>')
def download_single(task_id: str, rel: str):
    res = tasks.result_dir(task_id)
    if not res:
        return Response('任务不存在或目录已清理', status=404, mimetype='text/plain')
    target = os.path.normpath(os.path.join(res, rel))
    if not is_within(res, target) or not os.path.isfile(target):
        return Response('文件不存在', status=404, mimetype='text/plain')
    return send_from_directory(res, rel, as_attachment=True)


@bp.route('/preview_result/<task_id>/<path:rel>')
def preview_result(task_id: str, rel: str):
    res = tasks.result_dir(task_id)
    if not res:
        return Response('任务不存在', status=404, mimetype='text/plain')
    target = os.path.normpath(os.path.join(res, rel))
    if not is_within(res, target) or not os.path.isfile(target):
        return Response('文件不存在', status=404, mimetype='text/plain')
    return send_from_directory(res, rel, mimetype='application/pdf')


@bp.route('/preview_inline/<task_id>/<path:rel>')
def preview_inline(task_id: str, rel: str):
    """内嵌 PDF.js viewer 的 HTML 页面，兼容所有浏览器（含移动端）。

    离线 fallback：如果 PDF.js 加载失败，自动降级为浏览器原生 PDF。
    """
    res = tasks.result_dir(task_id)
    if not res:
        return Response('任务不存在', status=404, mimetype='text/plain')
    target = os.path.normpath(os.path.join(res, rel))
    if not is_within(res, target) or not os.path.isfile(target):
        return Response('文件不存在', status=404, mimetype='text/plain')

    pdf_url = f'/preview_result/{task_id}/{rel}'
    # 用 Mozilla PDF.js viewer（需联网）；加载失败时回退到浏览器原生
    pdfjs_url = 'https://mozilla.github.io/pdf.js/web/viewer.html?file=' + pdf_url
    html = f'''<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>PDF Preview - {rel}</title>
<style>
  body, html {{ margin: 0; padding: 0; height: 100%; background: #525659; overflow: hidden; }}
  .toolbar {{ height: 40px; background: #323639; color: #fff; display: flex; align-items: center; padding: 0 16px; gap: 12px; font-family: -apple-system, sans-serif; font-size: 13px; }}
  .toolbar a {{ color: #fff; text-decoration: none; padding: 4px 10px; background: rgba(255,255,255,.1); border-radius: 4px; }}
  .toolbar a:hover {{ background: rgba(255,255,255,.2); }}
  .toolbar .title {{ flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; opacity: .8; }}
  .pdf-frame {{ width: 100%; height: calc(100% - 40px); border: none; }}
  .fallback {{ display: none; padding: 40px; color: #fff; text-align: center; font-family: sans-serif; }}
  .fallback a {{ color: #60a5fa; }}
</style>
</head>
<body>
<div class="toolbar">
  <span class="title">{rel}</span>
  <a href="{pdf_url}" target="_blank" rel="noopener">新窗口打开</a>
  <a href="/download/{task_id}/file/{rel}" download>下载</a>
</div>
<iframe class="pdf-frame" src="{pdfjs_url}"
        onload="try {{ this.contentWindow.PDFViewerApplication; }} catch(e) {{ showFallback(); }}"
        onerror="showFallback()"></iframe>
<div class="fallback" id="fallback">
  <h2>PDF.js 加载失败</h2>
  <p>可能是离线或 PDF.js CDN 不可用。试试：</p>
  <p><a href="{pdf_url}" target="_blank">在新窗口打开</a>（用浏览器内置 PDF 查看器）</p>
  <p><a href="/download/{task_id}/file/{rel}" download>下载 PDF 文件</a></p>
</div>
<script>
  // PDF.js 加载超时检测
  setTimeout(function() {{
    try {{
      var iframe = document.querySelector('.pdf-frame');
      // 尝试访问 PDFViewerApplication 跨域会抛错，说明 PDF.js 加载成功但跨域受限（也正常）
      // 这里只能检测 iframe 高度
      if (iframe.offsetHeight < 100) document.getElementById('fallback').style.display = 'block';
    }} catch (e) {{ /* ignore */ }}
  }}, 8000);
</script>
</body>
</html>'''
    return Response(html, mimetype='text/html')


"""Flask 路由层（页面 + 内部 AJAX）。业务逻辑在 uploads / jobs / tasks / renderer 中。"""
import logging
import os

from flask import (
    Blueprint, Response, current_app, jsonify, render_template, request, send_from_directory,
)

from . import branding, jobs, tasks
from .config import (
    ALLOWED_MD_EXTS, ALLOWED_WORD_EXTS, CONVERSION_TIMEOUT, MAX_PASTE_BYTES, MAX_UPLOAD_MB,
    PASTE_DEFAULT_NAME, PREVIEW_TIMEOUT, OUTPUT_DIR,
)
from .errors import (
    AppError, E_EMPTY_CONTENT, E_FILE_TOO_LARGE, E_INVALID_MODE, E_INVALID_UPLOAD_TYPE, E_NO_FILES,
    E_PATH_TRAVERSAL, E_TASK_INVALID_STATE, E_TASK_NOT_FOUND, classify_exception, suggestion_for,
)
from .fonts import detect_available_fonts
from .themes import list_themes
from .code_themes import list_code_themes
from .renderer import render_markdown_to_pdf, engine_status
from .uploads import find_preview_files, safe_rel_path, save_folder_upload, save_zip_upload
from .utils import is_within

# 上传方式：zip=压缩包 / files=直接选文件（单文件或多选）/ folder=整个文件夹（前端粘贴文本走 /prepare_text）
UPLOAD_TYPES = ('zip', 'files', 'folder')

log = logging.getLogger(__name__)
bp = Blueprint('main', __name__)


def err_response(app_error: AppError):
    return jsonify(app_error.to_dict()), app_error.status


# ======================================================================
# 页面
# ======================================================================

@bp.route('/')
def index():
    return render_template(
        'index.html',
        max_upload_mb=branding.load().get('max_upload_mb') or MAX_UPLOAD_MB,
        available_fonts=detect_available_fonts(),
        brand=branding.public_brand(),
        themes=list_themes(),
        code_themes=list_code_themes(),
        engines=engine_status(),
    )


@bp.route('/healthz')
def healthz():
    from . import __version__
    return jsonify(status='ok', version=__version__, engines=engine_status())


@bp.route('/history')
def history_page():
    """任务历史页（独立页面）。"""
    return render_template('history.html', brand=branding.public_brand())


@bp.route('/sample/<name>')
def sample(name: str):
    import pathlib
    safe = pathlib.Path(name).name
    if safe != name:
        return err_response(AppError(E_PATH_TRAVERSAL, '非法文件名', status=400))
    sample_dir = os.path.join(current_app.root_path, 'samples')
    full = os.path.join(sample_dir, safe)
    if not os.path.isfile(full) or not is_within(sample_dir, full):
        return err_response(AppError('sample_not_found', '示例文件不存在', status=404))
    return send_from_directory(sample_dir, safe, as_attachment=True)


# ======================================================================
# 上传
# ======================================================================

@bp.route('/prepare_upload', methods=['POST'])
def prepare_upload():
    mode = request.form.get('mode')
    upload_type = request.form.get('upload_type')

    if mode not in ('markdown', 'word'):
        return err_response(AppError(E_INVALID_MODE, f'不支持的模式: {mode}', '请选择 Markdown 或 Word'))
    if upload_type not in UPLOAD_TYPES:
        return err_response(AppError(E_INVALID_UPLOAD_TYPE, f'不支持的上传类型: {upload_type}',
                                     '请选择 ZIP、文件或文件夹'))

    task_id = tasks.create(mode)
    try:
        src_dir = tasks.source_dir(task_id)
        if not src_dir:
            raise AppError('internal_error', '任务目录创建失败', status=500)
        if upload_type in ('folder', 'files'):
            files = request.files.getlist('files[]')
            if not files:
                raise AppError(E_NO_FILES, '未选择任何文件', '请先选择要转换的文件')
            result = save_folder_upload(files, src_dir, mode)
            if result['kept'] == 0:
                allowed = ALLOWED_MD_EXTS if mode == 'markdown' else ALLOWED_WORD_EXTS
                raise AppError(
                    'no_matching_files',
                    f'没有可处理的 {", ".join(sorted(allowed))} 文件',
                    f'已跳过 {result["skipped"]} 个非目标文件。请确认文件夹中包含对应类型的文件。',
                )
        else:
            save_zip_upload(request.files.get('zipfile'), task_id, src_dir)
    except AppError:
        tasks.delete_task(task_id)
        raise
    except Exception as e:
        tasks.delete_task(task_id)
        raise classify_exception(e) from e

    preview_files = find_preview_files(task_id, mode)
    if not preview_files and mode == 'markdown':
        tasks.update(task_id, state=tasks.STATE_EMPTY)
        return jsonify(task_id=task_id, preview_files=[], warning='uploaded_but_no_md')

    tasks.update(task_id, state=tasks.STATE_READY,
                 title=f'{len(preview_files) or ""}'.strip())
    return jsonify(task_id=task_id, preview_files=preview_files,
                   source_count=len(preview_files))


@bp.route('/prepare_text', methods=['POST'])
def prepare_text():
    """粘贴 Markdown 文本建任务：落盘为任务源文件后，走与上传完全相同的预览/转换流水线。"""
    data = request.get_json(silent=True) or {}
    mode = data.get('mode') or 'markdown'
    if mode != 'markdown':
        raise AppError(E_INVALID_MODE, f'粘贴文本不支持模式: {mode}', '请切换到 Markdown 模式后再试')

    content = data.get('content')
    if not isinstance(content, str) or not content.strip():
        raise AppError(E_EMPTY_CONTENT, '粘贴内容为空', suggestion_for(E_EMPTY_CONTENT))

    raw_bytes = len(content.encode('utf-8'))
    if raw_bytes > MAX_PASTE_BYTES:
        raise AppError(E_FILE_TOO_LARGE,
                       f'文本超过上限（{raw_bytes // 1024} KB > {MAX_PASTE_BYTES // 1024} KB）',
                       '请拆分内容，或改为上传 ZIP 压缩包', status=413)

    filename = (data.get('filename') or '').strip() if isinstance(data.get('filename'), str) else ''
    if filename:
        rel = safe_rel_path(filename)
        if not rel:
            raise AppError(E_PATH_TRAVERSAL, '文件名不合法', '请只填写文件名，不要包含 .. 或绝对路径')
    else:
        rel = PASTE_DEFAULT_NAME
    if not rel.lower().endswith(tuple(ALLOWED_MD_EXTS)):
        rel += '.md'
    rel = '/'.join(part[:60] for part in rel.replace('\\', '/').split('/'))

    task_id = tasks.create(mode)
    try:
        src_dir = tasks.source_dir(task_id)
        if not src_dir:
            raise AppError('internal_error', '任务目录创建失败', status=500)
        dest = os.path.normpath(os.path.join(src_dir, *rel.split('/')))
        if not is_within(src_dir, dest):
            raise AppError(E_PATH_TRAVERSAL, '检测到非法的文件路径', suggestion_for(E_PATH_TRAVERSAL), status=403)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        # 去 NUL 字符，统一换行；文本内容按 UTF-8 落盘
        with open(dest, 'w', encoding='utf-8', newline='\n') as f:
            f.write(content.replace('\x00', ''))
    except AppError:
        tasks.delete_task(task_id)
        raise
    except Exception as e:
        tasks.delete_task(task_id)
        raise classify_exception(e) from e

    preview_files = find_preview_files(task_id, mode)
    tasks.update(task_id, state=tasks.STATE_READY, title=rel)
    return jsonify(task_id=task_id, preview_files=preview_files,
                   source_count=len(preview_files), filename=rel)


@bp.route('/append_files/<task_id>', methods=['POST'])
def append_files(task_id: str):
    """向已有任务追加文件（不重置 task_id）。"""
    info = tasks.get(task_id)
    if not info:
        raise AppError(E_TASK_NOT_FOUND, '任务不存在或已过期', '请重新上传文件', status=404)
    src_dir = tasks.source_dir(task_id)
    if not src_dir:
        raise AppError(E_TASK_NOT_FOUND, '任务目录已丢失', '请重新上传文件', status=404)

    mode = info.get('mode', 'markdown')
    upload_type = request.form.get('upload_type', 'zip')
    if upload_type not in UPLOAD_TYPES:
        raise AppError(E_INVALID_UPLOAD_TYPE, '不支持的上传类型', '请选择 ZIP、文件或文件夹')

    added = 0
    try:
        if upload_type in ('folder', 'files'):
            files = request.files.getlist('files[]')
            added = save_folder_upload(files, src_dir, mode)['kept']
        else:
            save_zip_upload(request.files.get('zipfile'), task_id, src_dir)
            added = len(find_preview_files(task_id, mode))
    except AppError:
        raise
    except Exception as e:
        raise classify_exception(e) from e

    preview_files = find_preview_files(task_id, mode)
    return jsonify(task_id=task_id, preview_files=preview_files, added=added)


# ======================================================================
# 转换
# ======================================================================

@bp.route('/start_conversion', methods=['POST'])
def start_conversion():
    data = request.get_json(silent=True) or {}
    task_id = data.get('task_id')
    style_options = data.get('style_options') or {}

    if not task_id or not isinstance(task_id, str):
        raise AppError(E_TASK_NOT_FOUND, '无效的任务 ID', status=404)

    info = tasks.get(task_id)
    if not info:
        raise AppError(E_TASK_NOT_FOUND, '任务不存在或已过期', '请重新上传文件', status=404)
    if not tasks.source_dir(task_id):
        raise AppError(E_TASK_NOT_FOUND, '任务目录已丢失', '请重新上传文件', status=404)

    state = info.get('state')
    if state not in (tasks.STATE_READY, tasks.STATE_EMPTY, tasks.STATE_FAILURE,
                     tasks.STATE_CANCELLED, tasks.STATE_SUCCESS):
        raise AppError(E_TASK_INVALID_STATE,
                       f'当前状态 "{state}" 不能开始转换',
                       '请等待当前任务完成或取消后重试', status=409)

    if state == tasks.STATE_SUCCESS:
        # 重跑：清空上次结果
        res = tasks.result_dir(task_id)
        if res and os.path.isdir(res):
            for name in os.listdir(res):
                p = os.path.join(res, name)
                try:
                    if os.path.isfile(p):
                        os.remove(p)
                except OSError:
                    pass

    position = jobs.submit(task_id, style_options)
    return jsonify(task_id=task_id, message='转换已加入队列',
                   queue_position=position, state=tasks.STATE_QUEUED)


@bp.route('/cancel/<task_id>', methods=['POST'])
def cancel_task(task_id: str):
    result = jobs.cancel(task_id)
    return jsonify(task_id=task_id, state=tasks.STATE_CANCELLED, **result)


@bp.route('/preview', methods=['POST'])
def preview_pdf():
    data = request.get_json(silent=True) or {}
    task_id = data.get('task_id')
    style_options = data.get('style_options') or {}
    rel = data.get('preview_file')

    if not task_id or not isinstance(task_id, str):
        raise AppError('missing_param', '请求参数缺失', '请刷新页面重试')
    if not rel or not isinstance(rel, str):
        raise AppError('missing_param', '未指定预览文件', '请选择要预览的文件')

    src_dir = tasks.source_dir(task_id)
    if not src_dir:
        raise AppError(E_TASK_NOT_FOUND, '任务已过期', '请重新上传文件', status=404)

    abs_path = os.path.normpath(os.path.join(src_dir, rel))
    if not is_within(src_dir, abs_path):
        raise AppError(E_PATH_TRAVERSAL, '检测到非法的文件路径', status=403)
    if not os.path.isfile(abs_path):
        raise AppError('file_not_found', '预览文件不存在', '文件可能在转换中被删除，请重新上传', status=404)
    if not abs_path.lower().endswith(tuple(ALLOWED_MD_EXTS)):
        raise AppError('invalid_file_type', '只能预览 Markdown 文件', '请选择 .md 文件', status=400)

    try:
        pdf_bytes = render_markdown_to_pdf(abs_path, style_options, timeout=PREVIEW_TIMEOUT)
        resp = Response(pdf_bytes, mimetype='application/pdf')
        resp.headers['Cache-Control'] = 'no-store'
        return resp
    except AppError as e:
        return Response(f'预览失败：{e.message}\n建议：{e.suggestion}',
                        status=e.status, mimetype='text/plain; charset=utf-8')
    except Exception as e:
        app_err = classify_exception(e)
        log.warning('Preview failed for %s: %s', rel, e)
        return Response(f'预览失败：{app_err.message}\n建议：{app_err.suggestion}',
                        status=app_err.status, mimetype='text/plain; charset=utf-8')


@bp.route('/status/<task_id>')
def status(task_id: str):
    logs = tasks.get_and_clear_logs(task_id)
    info = tasks.get(task_id) or tasks.load_task(task_id) or {}
    return jsonify(
        task_id=task_id,
        state=info.get('state', 'UNKNOWN'),
        progress=info.get('progress', 0),
        logs=logs,
        error=info.get('error'),
        error_code=info.get('error_code'),
        suggestion=info.get('suggestion'),
        result_url=info.get('result_url'),
        result_files=info.get('result_files', []),
        engine=info.get('engine'),
        duration=info.get('duration'),
        total_pages=info.get('total_pages'),
        success_count=info.get('success_count'),
        fail_count=info.get('fail_count'),
        queue_position=_queue_position(task_id),
    )


def _queue_position(task_id: str) -> int:
    return 0


# ======================================================================
# 下载 / 预览
# ======================================================================

@bp.route('/download/<task_id>')
def download_zip(task_id: str):
    td = tasks.task_dir(task_id)
    if not td:
        return Response('任务不存在或目录已清理', status=404, mimetype='text/plain; charset=utf-8')
    info = tasks.get(task_id) or tasks.load_task(task_id) or {}
    if info.get('state') != tasks.STATE_SUCCESS:
        return Response('任务未完成', status=409, mimetype='text/plain; charset=utf-8')
    zip_name = f'converted_{task_id[:8]}.zip'
    if not os.path.isfile(os.path.join(td, zip_name)):
        return Response('结果文件不存在或已过期', status=404, mimetype='text/plain; charset=utf-8')
    return send_from_directory(td, zip_name, as_attachment=True)


@bp.route('/download/<task_id>/csv')
def download_csv(task_id: str):
    res = tasks.result_dir(task_id)
    if not res:
        return Response('任务不存在', status=404, mimetype='text/plain; charset=utf-8')
    csv_path = os.path.join(res, '转换结果汇总.csv')
    if not os.path.isfile(csv_path):
        return Response('汇总报告不存在', status=404, mimetype='text/plain; charset=utf-8')
    return send_from_directory(res, '转换结果汇总.csv', as_attachment=True,
                               download_name=f'results_{task_id[:8]}.csv')


@bp.route('/download/<task_id>/file/<path:rel>')
def download_single(task_id: str, rel: str):
    res = tasks.result_dir(task_id)
    if not res:
        return Response('任务不存在或目录已清理', status=404, mimetype='text/plain; charset=utf-8')
    target = os.path.normpath(os.path.join(res, rel))
    if not is_within(res, target) or not os.path.isfile(target):
        return Response('文件不存在', status=404, mimetype='text/plain; charset=utf-8')
    return send_from_directory(res, rel, as_attachment=True)


@bp.route('/preview_result/<task_id>/<path:rel>')
def preview_result(task_id: str, rel: str):
    res = tasks.result_dir(task_id)
    if not res:
        return Response('任务不存在', status=404, mimetype='text/plain; charset=utf-8')
    target = os.path.normpath(os.path.join(res, rel))
    if not is_within(res, target) or not os.path.isfile(target):
        return Response('文件不存在', status=404, mimetype='text/plain; charset=utf-8')
    return send_from_directory(res, rel, mimetype='application/pdf')


@bp.route('/preview_inline/<task_id>/<path:rel>')
def preview_inline(task_id: str, rel: str):
    """离线可用的 PDF 内嵌预览页（浏览器原生 PDF 渲染，不依赖外网 CDN）。"""
    res = tasks.result_dir(task_id)
    if not res:
        return Response('任务不存在', status=404, mimetype='text/plain; charset=utf-8')
    target = os.path.normpath(os.path.join(res, rel))
    if not is_within(res, target) or not os.path.isfile(target):
        return Response('文件不存在', status=404, mimetype='text/plain; charset=utf-8')

    pdf_url = f'/preview_result/{task_id}/{rel}'
    from markupsafe import escape
    safe_rel = escape(rel)
    html = f'''<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{safe_rel} · 预览</title>
<style>
  :root {{ color-scheme: light dark; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; height: 100vh; display: flex; flex-direction: column;
         background: #525659; font-family: -apple-system, "Segoe UI", "Microsoft YaHei", sans-serif; }}
  .toolbar {{ flex: 0 0 44px; display: flex; align-items: center; gap: 10px; padding: 0 14px;
             background: #2b2f33; color: #e8eaed; font-size: 13px; }}
  .toolbar .title {{ flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; opacity: .85; }}
  .toolbar a {{ color: #e8eaed; text-decoration: none; padding: 5px 11px; border-radius: 6px;
               background: rgba(255,255,255,.1); }}
  .toolbar a:hover {{ background: rgba(255,255,255,.2); }}
  iframe {{ flex: 1; width: 100%; border: none; background: #525659; }}
</style></head>
<body>
<div class="toolbar">
  <span class="title">{safe_rel}</span>
  <a href="{pdf_url}" target="_blank" rel="noopener">新窗口打开</a>
  <a href="/download/{task_id}/file/{rel}" download>下载</a>
</div>
<iframe src="{pdf_url}" title="PDF 预览"></iframe>
</body></html>'''
    return Response(html, mimetype='text/html')


# ======================================================================
# 元数据
# ======================================================================

@bp.route('/api/meta')
def api_meta():
    """前端初始化所需元数据（模板 / 代码主题 / 字体 / 引擎）。"""
    return jsonify(
        brand=branding.public_brand(),
        themes=list_themes(),
        code_themes=list_code_themes(),
        fonts=detect_available_fonts(),
        engines=engine_status(),
        max_upload_mb=branding.load().get('max_upload_mb') or MAX_UPLOAD_MB,
        conversion_timeout=CONVERSION_TIMEOUT,
        queue=jobs.stats(),
    )


@bp.route('/api/history')
def api_history():
    """任务历史列表。"""
    items = []
    for t in tasks.all_tasks():
        item = {
            'id': t.get('id') or _find_id(t),
            'mode': t.get('mode'),
            'state': t.get('state'),
            'progress': t.get('progress'),
            'created_at': t.get('created_at'),
            'updated_at': t.get('updated_at'),
            'duration': t.get('duration'),
            'success_count': t.get('success_count'),
            'fail_count': t.get('fail_count'),
            'total_pages': t.get('total_pages'),
            'error_code': t.get('error_code'),
            'error': t.get('error'),
            'result_url': t.get('result_url'),
            'engine': t.get('engine'),
            'recovered': t.get('recovered', False),
            'title': t.get('title') or '',
            'preview_url': _first_preview_url(t),
        }
        if not item['id']:
            item['id'] = _find_id(t)
        items.append(item)
    return jsonify(tasks=items, total=len(items), queue=jobs.stats())


def _find_id(t: dict) -> str:
    tdir = t.get('task_dir') or ''
    return os.path.basename(tdir) if tdir else ''


def _first_preview_url(info: dict):
    """历史列表的「查看」入口：取第一个成功结果的预览地址（无结果返回 None）。"""
    for item in info.get('result_files') or []:
        if item.get('preview_url'):
            return item['preview_url']
    return None


@bp.route('/api/history/<task_id>', methods=['DELETE'])
def api_delete_task(task_id: str):
    info = tasks.get(task_id) or tasks.load_task(task_id)
    if not info:
        raise AppError(E_TASK_NOT_FOUND, '任务不存在', '请刷新列表', status=404)
    if info.get('state') in (tasks.STATE_QUEUED, tasks.STATE_RUNNING):
        try:
            jobs.cancel(task_id)
        except AppError:
            pass
    tasks.delete_task(task_id)
    return jsonify(ok=True, task_id=task_id, deleted=True)


@bp.route('/api/themes', methods=['GET'])
def api_themes():
    return jsonify(themes=list_themes(), code_themes=list_code_themes())


@bp.route('/api/engines')
def api_engines():
    return jsonify(engine_status())


@bp.route('/api/system')
def api_system():
    from . import __version__
    return jsonify(
        version=__version__,
        queue=jobs.stats(),
        engines=engine_status(),
        brand=branding.public_brand(),
    )

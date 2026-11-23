
"""REST API（给集成方程序调用）：API Key 鉴权 + 统一错误响应 + 同步转换接口。

端点一览（前缀 /api/v1）：
    GET  /api/v1/ping                     健康检查（无需鉴权）
    GET  /api/v1/usage                    API Key 额度
    GET  /api/v1/tasks                    任务列表
    POST /api/v1/tasks                    上传文件创建任务（multipart）
    POST /api/v1/tasks/<id>/convert       开始转换（异步）
    GET  /api/v1/tasks/<id>              查询状态
    POST /api/v1/tasks/<id>/cancel       取消任务
    GET  /api/v1/tasks/<id>/download     ZIP 下载
    GET  /api/v1/tasks/<id>/files/<rel>  单文件下载
    POST /api/v1/convert/sync            同步转换：上传 .md / .docx 直接回 PDF 流
"""
import logging
import os
import tempfile

from flask import Blueprint, Response, jsonify, request, send_file

from . import __version__, jobs, tasks
from .auth import require_api_key, usage_snapshot
from .config import ALLOWED_MD_EXTS, ALLOWED_WORD_EXTS, CONVERSION_TIMEOUT, PREVIEW_TIMEOUT
from .errors import (
    AppError, E_INVALID_MODE, E_INVALID_REQUEST, E_NO_FILES, E_TASK_NOT_FOUND,
    classify_exception,
)
from .renderer import render_markdown_to_pdf
from .uploads import find_preview_files, save_folder_upload, save_zip_upload
from .word import convert_word_sync

log = logging.getLogger(__name__)
api = Blueprint('api', __name__, url_prefix='/api/v1')


def _ok(payload=None, status=200):
    body = {'ok': True}
    if payload:
        body.update(payload)
    return jsonify(body), status


@api.errorhandler(AppError)
def _handle_app_error(e: AppError):
    return jsonify(e.to_dict()), e.status


@api.route('/ping')
def ping():
    return _ok({'version': __version__, 'service': 'md2pdf', 'time': _now()})


@api.route('/usage')
@require_api_key
def usage():
    return _ok({'usage': usage_snapshot()})


@api.route('/tasks', methods=['GET'])
@require_api_key
def list_tasks():
    items = []
    for t in tasks.all_tasks():
        tdir = t.get('task_dir') or ''
        items.append({
            'id': t.get('id') or (os.path.basename(tdir) if tdir else ''),
            'mode': t.get('mode'),
            'state': t.get('state'),
            'progress': t.get('progress', 0),
            'created_at': t.get('created_at'),
            'duration': t.get('duration'),
            'success_count': t.get('success_count'),
            'fail_count': t.get('fail_count'),
            'total_pages': t.get('total_pages'),
            'error_code': t.get('error_code'),
        })
    return _ok({'tasks': items, 'total': len(items)})


@api.route('/tasks', methods=['POST'])
@require_api_key
def create_task():
    """multipart: mode=markdown|word, 上传 zipfile 或 files[]。"""
    mode = request.form.get('mode', 'markdown')
    if mode not in ('markdown', 'word'):
        raise AppError(E_INVALID_MODE, f'不支持的模式: {mode}', 'mode 只能是 markdown 或 word')
    task_id = tasks.create(mode)
    try:
        src_dir = tasks.source_dir(task_id)
        if not src_dir:
            raise AppError('internal_error', '任务目录创建失败', status=500)
        zip_file = request.files.get('zipfile')
        files = request.files.getlist('files[]')
        if zip_file and zip_file.filename:
            save_zip_upload(zip_file, task_id, src_dir)
        elif files:
            result = save_folder_upload(files, src_dir, mode)
            if result['kept'] == 0:
                raise AppError(E_NO_FILES, '没有可处理的文件', '请上传 .md/.docx 文件或 ZIP 包')
        else:
            raise AppError(E_NO_FILES, '未收到文件', '请用 zipfile 或 files[] 字段上传文件')
    except AppError:
        tasks.delete_task(task_id)
        raise
    except Exception as e:
        tasks.delete_task(task_id)
        raise classify_exception(e) from e

    preview_files = find_preview_files(task_id, mode)
    tasks.update(task_id, state=tasks.STATE_READY, title=f'{len(preview_files)} 个文件')
    return _ok({'task_id': task_id, 'preview_files': preview_files}, status=201)


@api.route('/tasks/<task_id>', methods=['GET'])
@require_api_key
def task_status(task_id: str):
    info = tasks.get(task_id) or tasks.load_task(task_id)
    if not info:
        raise AppError(E_TASK_NOT_FOUND, '任务不存在', '请确认 task_id 是否正确', status=404)
    logs = tasks.get_and_clear_logs(task_id)
    return _ok({
        'task': {
            'id': task_id,
            'mode': info.get('mode'),
            'state': info.get('state'),
            'progress': info.get('progress', 0),
            'error': info.get('error'),
            'error_code': info.get('error_code'),
            'suggestion': info.get('suggestion'),
            'result_url': info.get('result_url'),
            'result_files': info.get('result_files', []),
            'duration': info.get('duration'),
            'total_pages': info.get('total_pages'),
            'success_count': info.get('success_count'),
            'fail_count': info.get('fail_count'),
            'engine': info.get('engine'),
        },
        'logs': logs,
    })


@api.route('/tasks/<task_id>/convert', methods=['POST'])
@require_api_key
def start_convert(task_id: str):
    info = tasks.get(task_id)
    if not info:
        raise AppError(E_TASK_NOT_FOUND, '任务不存在', '请确认 task_id 是否正确', status=404)
    payload = request.get_json(silent=True) or {}
    style_options = payload.get('style_options') or {}
    position = jobs.submit(task_id, style_options)
    return _ok({'task_id': task_id, 'state': tasks.STATE_QUEUED, 'queue_position': position}, 202)


@api.route('/tasks/<task_id>/cancel', methods=['POST'])
@require_api_key
def cancel_convert(task_id: str):
    result = jobs.cancel(task_id)
    return _ok({'task_id': task_id, 'state': tasks.STATE_CANCELLED, **result})


@api.route('/tasks/<task_id>/download')
@require_api_key
def download_zip(task_id: str):
    td = tasks.task_dir(task_id)
    if not td:
        raise AppError(E_TASK_NOT_FOUND, '任务目录不存在', '任务可能已过期', status=404)
    name = f'converted_{task_id[:8]}.zip'
    path = os.path.join(td, name)
    if not os.path.isfile(path):
        raise AppError('result_not_ready', '结果尚未生成', '请等待任务状态变为 SUCCESS', status=409)
    return send_file(path, as_attachment=True, download_name=name, mimetype='application/zip')


@api.route('/tasks/<task_id>/files/<path:rel>')
@require_api_key
def download_file(task_id: str, rel: str):
    from .utils import is_within
    res = tasks.result_dir(task_id)
    if not res:
        raise AppError(E_TASK_NOT_FOUND, '任务目录不存在', '任务可能已过期', status=404)
    target = os.path.normpath(os.path.join(res, rel))
    if not is_within(res, target) or not os.path.isfile(target):
        raise AppError('file_not_found', '文件不存在', '请确认文件路径', status=404)
    return send_file(target, as_attachment=True, download_name=os.path.basename(target))


@api.route('/convert/sync', methods=['POST'])
@require_api_key
def convert_sync():
    """同步转换：适合小文件。返回 application/pdf 字节流。

    multipart 字段：
        file  —— .md / .markdown / .docx
        style —— JSON 字符串（可选）
    """
    upload = request.files.get('file')
    if not upload or not upload.filename:
        raise AppError(E_NO_FILES, '未收到文件', '请用 file 字段上传 .md 或 .docx 文件')
    name = os.path.basename(upload.filename).lower()
    style_json = request.form.get('style') or '{}'
    import json
    try:
        style_options = json.loads(style_json) if style_json.strip() else {}
    except json.JSONDecodeError as e:
        raise AppError(E_INVALID_REQUEST, f'style 不是合法 JSON: {e}',
                       'style 需为 JSON 对象字符串') from e

    workdir = tempfile.mkdtemp(prefix='md2pdf-sync-')
    try:
        if name.endswith(tuple(ALLOWED_MD_EXTS)):
            src = os.path.join(workdir, 'input.md')
            upload.save(src)
            out = os.path.join(workdir, 'output.pdf')
            render_markdown_to_pdf(src, style_options, out_path=out, timeout=PREVIEW_TIMEOUT)
            with open(out, 'rb') as f:
                data = f.read()
            return Response(data, mimetype='application/pdf', headers={
                'Content-Disposition': 'attachment; filename="converted.pdf"',
            })
        if name.endswith(tuple(ALLOWED_WORD_EXTS)):
            ext = os.path.splitext(name)[1]
            src = os.path.join(workdir, 'input' + ext)
            upload.save(src)
            out = os.path.join(workdir, 'output.pdf')
            convert_word_sync(src, out, style_options)
            with open(out, 'rb') as f:
                data = f.read()
            return Response(data, mimetype='application/pdf', headers={
                'Content-Disposition': 'attachment; filename="converted.pdf"',
            })
        raise AppError('invalid_file_type', '同步接口仅支持 .md / .docx',
                       '请改用异步任务接口上传 ZIP 包')
    finally:
        import shutil
        shutil.rmtree(workdir, ignore_errors=True)


def _now() -> str:
    import time
    return time.strftime('%Y-%m-%d %H:%M:%S')


def register(app) -> None:
    """注册 API 蓝图 + 统一错误处理（捕获蓝图外异常）。"""
    app.register_blueprint(api)

    @app.errorhandler(AppError)
    def _app_error(e: AppError):
        return jsonify(e.to_dict()), e.status

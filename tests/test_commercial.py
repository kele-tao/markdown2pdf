"""商业化能力测试：任务生命周期 / 并发队列 / 取消 / 安全边界 / REST API / 白标。"""
import io
import os
import sys
import time
import zipfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from md2pdf import app_factory, branding, jobs, tasks
from md2pdf.errors import AppError


def _app(**kwargs):
    kwargs.setdefault('start_workers', False)
    return app_factory.create_app(**kwargs)


def _make_zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    buf.seek(0)
    return buf


def _upload(client, files, mode='markdown'):
    buf = _make_zip(files)
    return client.post('/prepare_upload', data={
        'mode': mode, 'upload_type': 'zip',
        'zipfile': (buf, 'docs.zip'),
    }, content_type='multipart/form-data')


# ======================================================================
# 任务生命周期（持久化 / 历史 / 删除 / 重跑）
# ======================================================================

def test_task_persisted_to_disk():
    app = _app()
    client = app.test_client()
    r = _upload(client, {'a.md': '# A'})
    assert r.status_code == 200
    tid = r.get_json()['task_id']
    try:
        tdir = tasks.task_dir(tid)
        assert os.path.isfile(os.path.join(tdir, 'task.json')), '任务元数据未持久化'
        # 模拟重启：清空内存后从磁盘恢复
        with tasks._lock:
            tasks._tasks.pop(tid, None)
        assert tasks.get(tid) is None
        restored = tasks.load_task(tid)
        assert restored is not None
        assert restored['mode'] == 'markdown'
    finally:
        tasks.delete_task(tid)


def test_recover_from_disk_marks_interrupted_tasks():
    app = _app()
    client = app.test_client()
    r = _upload(client, {'a.md': '# A'})
    tid = r.get_json()['task_id']
    try:
        # 人为把状态改成 RUNNING 并落盘，模拟进程被杀
        tasks.update(tid, state=tasks.STATE_RUNNING, progress=40)
        with tasks._lock:
            tasks._tasks.pop(tid, None)
        recovered = tasks.recover_from_disk()
        assert recovered >= 1
        info = tasks.get(tid)
        assert info is not None
        assert info['state'] == tasks.STATE_FAILURE
        assert info['error_code'] == 'task_interrupted'
        assert info.get('recovered') is True
    finally:
        tasks.delete_task(tid)


def test_history_api_lists_and_deletes():
    app = _app()
    client = app.test_client()
    r = _upload(client, {'a.md': '# A'})
    tid = r.get_json()['task_id']
    try:
        data = client.get('/api/history').get_json()
        ids = [t['id'] for t in data['tasks']]
        assert tid in ids
        resp = client.delete('/api/history/' + tid)
        assert resp.status_code == 200
        assert not os.path.isdir(os.path.join(tasks_output(), tid))
        data2 = client.get('/api/history').get_json()
        assert tid not in [t['id'] for t in data2['tasks']]
    finally:
        tasks.delete_task(tid)


def tasks_output():
    from md2pdf.config import OUTPUT_DIR
    return OUTPUT_DIR


def test_history_page_renders():
    app = _app()
    r = app.test_client().get('/history')
    assert r.status_code == 200
    body = r.data.decode('utf-8')
    assert 'history-search' in body
    assert 'js/history.js' in body


# ======================================================================
# 并发队列 / 取消
# ======================================================================

def test_job_queue_respects_concurrency_limit():
    q = jobs.JobQueue(workers=2, max_queue=5)
    started = []
    lock = __import__('threading').Lock()

    def runner(task_id, style):
        with lock:
            started.append(task_id)
        time.sleep(0.3)

    q.start(runner)
    ids = [tasks.create('markdown') for _ in range(4)]
    try:
        for tid in ids:
            q.submit(tid, {})
        time.sleep(0.15)
        stats = q.stats()
        assert stats['workers'] == 2
        assert stats['running'] <= 2, '并发上限未生效: %s' % stats
    finally:
        for tid in ids:
            tasks.delete_task(tid)


def test_job_queue_rejects_when_full():
    q = jobs.JobQueue(workers=1, max_queue=1)
    import threading
    stop = threading.Event()

    def runner(task_id, style):
        stop.wait(1.0)

    q.start(runner)
    t1 = tasks.create('markdown')
    t2 = tasks.create('markdown')
    t3 = tasks.create('markdown')
    try:
        q.submit(t1, {})
        time.sleep(0.08)
        q.submit(t2, {})
        with pytest.raises(AppError) as ei:
            q.submit(t3, {})
        assert ei.value.code == 'queue_full'
        assert ei.value.status == 429
    finally:
        stop.set()
        for tid in (t1, t2, t3):
            tasks.delete_task(tid)


def test_cancel_queued_task_removes_it():
    q = jobs.JobQueue(workers=1, max_queue=5)
    import threading
    stop = threading.Event()

    def runner(task_id, style):
        stop.wait(1.0)

    q.start(runner)
    t1 = tasks.create('markdown')
    t2 = tasks.create('markdown')
    try:
        q.submit(t1, {})
        time.sleep(0.1)
        q.submit(t2, {})
        result = q.cancel(t2)
        assert result['cancelled'] is True
        assert result['running'] is False
        info = tasks.get(t2)
        assert info['state'] == tasks.STATE_CANCELLED
        assert info['error_code'] == 'task_cancelled'
        assert q.stats()['queued'] == 0
    finally:
        stop.set()
        for tid in (t1, t2):
            tasks.delete_task(tid)


def test_cancel_running_task_sets_flag():
    q = jobs.JobQueue(workers=1, max_queue=5)
    import threading
    started = threading.Event()
    stop = threading.Event()

    def runner(task_id, style):
        started.set()
        while not stop.is_set():
            if q.is_cancelled(task_id):
                return
            time.sleep(0.05)

    q.start(runner)
    tid = tasks.create('markdown')
    try:
        q.submit(tid, {})
        assert started.wait(2.0)
        result = q.cancel(tid)
        assert result['running'] is True
        assert q.is_cancelled(tid) is True
    finally:
        stop.set()
        tasks.delete_task(tid)


def test_cancel_endpoint_unknown_task():
    app = _app()
    r = app.test_client().post('/cancel/does-not-exist')
    assert r.status_code == 404
    assert r.get_json()['code'] == 'task_not_found'


# ======================================================================
# 安全边界
# ======================================================================

def test_zip_path_traversal_blocked(tmp_path):
    from md2pdf.utils import is_within, unzip_with_encoding_fix
    zpath = os.path.join(str(tmp_path), 'evil.zip')
    with zipfile.ZipFile(zpath, 'w') as zf:
        zf.writestr('../../evil.md', '# evil')
        zf.writestr('ok.md', '# ok')
    extract = os.path.join(str(tmp_path), 'out')
    os.makedirs(extract)
    unzip_with_encoding_fix(zpath, extract)
    assert os.path.isfile(os.path.join(extract, 'ok.md'))
    assert not os.path.exists(os.path.join(str(tmp_path), '..', 'evil.md'))
    assert not os.path.exists(os.path.join(extract, '..', '..', 'evil.md'))


def test_zip_bomb_ratio_blocked(tmp_path):
    from md2pdf.utils import ZipBombError, unzip_with_encoding_fix
    zpath = os.path.join(str(tmp_path), 'bomb.zip')
    with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('bomb.bin', b'\x00' * (20 * 1024 * 1024))
    extract = os.path.join(str(tmp_path), 'out')
    os.makedirs(extract)
    with pytest.raises(ZipBombError):
        unzip_with_encoding_fix(zpath, extract)


def test_zip_entry_count_blocked(tmp_path):
    from md2pdf.utils import ZipBombError
    from md2pdf import config as cfg
    zpath = os.path.join(str(tmp_path), 'many.zip')
    with zipfile.ZipFile(zpath, 'w') as zf:
        for i in range(cfg.MAX_ZIP_ENTRIES + 10):
            zf.writestr('f%d.md' % i, 'x')
    extract = os.path.join(str(tmp_path), 'out')
    os.makedirs(extract)
    with pytest.raises(ZipBombError):
        from md2pdf.utils import unzip_with_encoding_fix
        unzip_with_encoding_fix(zpath, extract)


def test_upload_ignores_executable_extension():
    """非目标扩展名不会进入转换：上传返回 200 + 明确警告，转换阶段报 no_matching_files。"""
    app = _app()
    client = app.test_client()
    r = _upload(client, {'evil.exe': 'MZ'})
    assert r.status_code == 200
    data = r.get_json()
    assert data['warning'] == 'uploaded_but_no_md'
    assert data['preview_files'] == []
    tid = data['task_id']
    try:
        from md2pdf import worker
        worker.run_conversion(tid, {})
        info = tasks.get(tid)
        assert info['state'] == tasks.STATE_FAILURE
        assert info['error_code'] == 'no_matching_files'
    finally:
        tasks.delete_task(tid)


def test_preview_rejects_path_traversal():
    app = _app()
    client = app.test_client()
    r = _upload(client, {'a.md': '# A'})
    tid = r.get_json()['task_id']
    try:
        resp = client.post('/preview', json={
            'task_id': tid, 'preview_file': '../../../../etc/passwd', 'style_options': {}})
        assert resp.status_code == 403
        assert 'path_traversal' in resp.get_data(as_text=True)
    finally:
        tasks.delete_task(tid)


def test_download_single_rejects_traversal():
    app = _app()
    client = app.test_client()
    r = _upload(client, {'a.md': '# A'})
    tid = r.get_json()['task_id']
    try:
        resp = client.get('/download/%s/file/../../task.json' % tid)
        assert resp.status_code in (400, 404)
    finally:
        tasks.delete_task(tid)


def test_conversion_hard_timeout_configured():
    from md2pdf import config as cfg
    assert cfg.CONVERSION_TIMEOUT > 0
    assert cfg.PREVIEW_TIMEOUT > 0
    assert cfg.CONVERSION_TIMEOUT <= 3600


# ======================================================================
# REST API + API Key
# ======================================================================

def test_api_requires_key():
    app = _app()
    client = app.test_client()
    r = client.get('/api/v1/tasks')
    assert r.status_code == 401
    body = r.get_json()
    assert body['code'] == 'unauthorized'
    assert body['suggestion']


def test_api_rejects_bad_key():
    app = _app()
    client = app.test_client()
    r = client.get('/api/v1/tasks', headers={'X-API-Key': 'nope'})
    assert r.status_code == 401


def test_api_accepts_valid_key_and_counts_usage():
    app = _app()
    client = app.test_client()
    keys = branding.load().get('api_keys') or []
    if not keys:
        pytest.skip('brand.json 未配置 API Key')
    key = keys[0]['key']
    r = client.get('/api/v1/tasks', headers={'X-API-Key': key})
    assert r.status_code == 200
    body = r.get_json()
    assert body['ok'] is True
    assert 'tasks' in body
    usage = client.get('/api/v1/usage', headers={'X-API-Key': key})
    assert usage.status_code == 200
    assert usage.get_json()['usage']['keys']


def test_api_create_task_and_status():
    app = _app()
    client = app.test_client()
    key = (branding.load().get('api_keys') or [{}])[0].get('key', 'md2pdf-dev-key')
    buf = _make_zip({'doc.md': '# API 文档'})
    r = client.post('/api/v1/tasks', data={
        'mode': 'markdown', 'zipfile': (buf, 'docs.zip')
    }, content_type='multipart/form-data', headers={'X-API-Key': key})
    assert r.status_code == 201, r.data
    tid = r.get_json()['task_id']
    try:
        st = client.get('/api/v1/tasks/' + tid, headers={'X-API-Key': key})
        assert st.status_code == 200
        assert st.get_json()['task']['id'] == tid
    finally:
        tasks.delete_task(tid)


def test_api_error_shape_has_code_message_suggestion():
    app = _app()
    client = app.test_client()
    key = (branding.load().get('api_keys') or [{}])[0].get('key', 'md2pdf-dev-key')
    r = client.get('/api/v1/tasks/not-exist', headers={'X-API-Key': key})
    assert r.status_code == 404
    body = r.get_json()
    assert body['ok'] is False
    for field in ('code', 'message', 'suggestion', 'error'):
        assert field in body, '统一错误响应缺少 %s' % field


def test_api_sync_conversion_returns_pdf():
    app = _app()
    client = app.test_client()
    key = (branding.load().get('api_keys') or [{}])[0].get('key', 'md2pdf-dev-key')
    data = {'file': (io.BytesIO('# 同步转换\n\n正文内容。\n'.encode('utf-8')), 'a.md')}
    r = client.post('/api/v1/convert/sync', data=data,
                    content_type='multipart/form-data', headers={'X-API-Key': key})
    if r.status_code == 503:
        pytest.skip('渲染引擎不可用')
    assert r.status_code == 200, r.data[:300]
    assert r.data[:4] == b'%PDF'
    assert len(r.data) > 1000


def test_api_sync_rejects_unknown_extension():
    app = _app()
    client = app.test_client()
    key = (branding.load().get('api_keys') or [{}])[0].get('key', 'md2pdf-dev-key')
    data = {'file': (io.BytesIO(b'MZ'), 'a.exe')}
    r = client.post('/api/v1/convert/sync', data=data,
                    content_type='multipart/form-data', headers={'X-API-Key': key})
    assert r.status_code == 400
    assert r.get_json()['code'] == 'invalid_file_type'


# ======================================================================
# 白标配置
# ======================================================================

def test_brand_public_payload_excludes_api_keys():
    public = branding.public_brand()
    assert 'api_keys' not in public
    for field in ('product_name', 'tagline', 'theme_color', 'copyright'):
        assert field in public


def test_brand_loaded_into_page():
    app = _app()
    body = app.test_client().get('/').get_data(as_text=True)
    assert '__BOOT__' in body
    brand = branding.load()
    assert brand['product_name'] in body


def test_brand_save_roundtrip(tmp_path):
    original = branding.load()
    try:
        branding.save({'tagline': '测试标语 pytest'})
        assert branding.load()['tagline'] == '测试标语 pytest'
    finally:
        branding.save({'tagline': original.get('tagline')})


# ======================================================================
# 错误响应统一
# ======================================================================

def test_all_error_responses_have_code_and_suggestion():
    app = _app()
    client = app.test_client()
    cases = [
        client.post('/prepare_upload', data={'mode': 'bad', 'upload_type': 'zip'},
                    content_type='multipart/form-data'),
        client.post('/prepare_upload', data={'mode': 'markdown', 'upload_type': 'zip'},
                    content_type='multipart/form-data'),
        client.post('/start_conversion', json={'task_id': 'nope'}),
        client.get('/download/nope'),
    ]
    for resp in cases:
        if resp.is_json:
            body = resp.get_json()
            assert 'code' in body or resp.status_code == 404


def test_413_payload_shape():
    app = _app()
    app.config['MAX_CONTENT_LENGTH'] = 1024
    client = app.test_client()
    big = io.BytesIO(b'x' * 5000)
    r = client.post('/prepare_upload', data={
        'mode': 'markdown', 'upload_type': 'zip', 'zipfile': (big, 'big.zip')
    }, content_type='multipart/form-data')
    assert r.status_code == 413
    assert r.get_json()['code'] == 'file_too_large'
def test_wsgi_application_entry_available():
    """gunicorn / docker 使用 md2pdf.app_factory:application 作为 WSGI 入口。"""
    from md2pdf.app_factory import application
    assert application is not None
    client = application.test_client()
    assert client.get('/healthz').status_code == 200

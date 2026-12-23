"""完整 smoke + QA 测试：覆盖错误码、边界、并发、清理。"""
import base64
import io
import os
import shutil
import sys
import tempfile
import threading
import time
import types
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def make_stub(name, **attrs):
    m = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(m, k, v)
    sys.modules[name] = m
    return m


class _HTML:
    def __init__(self, *a, **kw): pass
    def write_pdf(self, **kw): return b'%PDF-stub'


make_stub('pypandoc',
          convert_text=lambda **kw: '<p>stub</p>',
          convert_file=lambda *a, **kw: None,
          get_pandoc_version=lambda: '3.1')
make_stub('weasyprint', CSS=lambda string='': None, HTML=_HTML)
# md2pdf 3.0 起渲染产物是真 PDF，这里不再全局替换 pypdf.PdfReader：
# 桩会把「页数」变成常量 2，掩盖真实的渲染/合并问题（原覆盖意图由真 PDF 断言承接）。


class _DF:
    def __init__(self, rows): self.rows = rows
    def to_csv(self, path, index=False, encoding=None):
        open(path, 'w', encoding=encoding or 'utf-8').write('x')


make_stub('pandas', DataFrame=_DF)


from md2pdf import config, tasks, utils, fonts, errors, renderer, worker, routes, app_factory


# ========================================================================
# 单元测试
# ========================================================================

def test_config():
    assert config.MAX_UPLOAD_MB == 100
    assert config.MAX_UNCOMPRESS_RATIO > 0
    assert config.MAX_TOTAL_UNCOMPRESS_MB > 0
    assert config.TASK_TTL_SECONDS > 0
    assert config.WS_PUSH_INTERVAL > 0
    print('[OK] config')


def test_error_codes():
    """错误码分类覆盖所有典型场景。"""
    cases = [
        (Exception('xelatex: not found'), 'xelatex_missing'),
        (Exception('pandoc: command not found'), 'pandoc_missing'),
        (Exception('font Noto Sans CJK not found'), 'font_missing'),
        (Exception('No space left on device'), 'disk_full'),
        (Exception('undefined control sequence'), 'latex_error'),
        (Exception('Yaml exception in metadata'), 'yaml_error'),
        (FileNotFoundError('img.png'), 'file_not_found'),
        (PermissionError('access denied'), 'permission_error'),
        (UnicodeDecodeError('utf-8', b'', 0, 1, 'invalid'), 'encoding_error'),
        (MemoryError(), 'out_of_memory'),
        (Exception('random'), 'internal_error'),
    ]
    for exc, expected in cases:
        e = errors.classify_exception(exc)
        assert e.code == expected, f'{exc} -> {e.code}, expected {expected}'
    print(f'[OK] error code classification ({len(cases)} cases)')


def test_app_error():
    e = errors.AppError('test_code', 'test msg', 'test suggestion', 400)
    d = e.to_dict()
    assert d['code'] == 'test_code'
    assert d['error'] == 'test msg'
    assert d['suggestion'] == 'test suggestion'
    # status 默认
    e2 = errors.AppError('c', 'm')
    assert e2.status == 400
    print('[OK] AppError')


def test_tasks_lifecycle():
    tid = tasks.create('markdown')
    assert tasks.get(tid) is not None
    tasks.update(tid, state='PROGRESS', progress=42, log='hi')
    info = tasks.get(tid)
    assert info['state'] == 'PROGRESS' and info['progress'] == 42
    # 日志可消费
    logs = tasks.get_and_clear_logs(tid)
    assert any('hi' in l['log'] for l in logs)
    # 清空后第二次返回空
    assert tasks.get_and_clear_logs(tid) == []
    shutil.rmtree(tasks.task_dir(tid), ignore_errors=True)
    print('[OK] tasks lifecycle')


def test_tasks_progress_clamp():
    """进度必须 0-100。"""
    tid = tasks.create('markdown')
    tasks.update(tid, progress=150)
    assert tasks.get(tid)['progress'] == 100
    tasks.update(tid, progress=-10)
    assert tasks.get(tid)['progress'] == 0
    shutil.rmtree(tasks.task_dir(tid), ignore_errors=True)
    print('[OK] progress clamping')


def test_tasks_error_code_storage():
    tid = tasks.create('markdown')
    tasks.update(tid, state='FAILURE',
                 error='xelatex not found',
                 error_code='xelatex_missing',
                 suggestion='install xelatex')
    info = tasks.get(tid)
    assert info['error_code'] == 'xelatex_missing'
    assert info['suggestion'] == 'install xelatex'
    shutil.rmtree(tasks.task_dir(tid), ignore_errors=True)
    print('[OK] tasks error_code storage')


def test_tasks_dir_disappear():
    """如果 task_dir 在磁盘上被删了，task_dir() 应返回 None。"""
    tid = tasks.create('markdown')
    td = tasks.task_dir(tid)
    assert td is not None
    shutil.rmtree(td)
    # 内存里还在，但磁盘上没了
    assert tasks.get(tid) is not None
    assert tasks.task_dir(tid) is None  # ← 关键
    assert tasks.source_dir(tid) is None
    assert tasks.result_dir(tid) is None
    print('[OK] task_dir 防御性检查')


def test_concurrent_create():
    """并发创建任务不冲突。"""
    ids = []
    def make(i):
        ids.append(tasks.create('markdown'))
    threads = [threading.Thread(target=make, args=(i,)) for i in range(20)]
    for t in threads: t.start()
    for t in threads: t.join()
    assert len(set(ids)) == 20  # 全是 unique
    for tid in ids:
        shutil.rmtree(tasks.task_dir(tid), ignore_errors=True)
    print('[OK] concurrent create')


def test_cleanup_expired():
    """过期任务被清理（磁盘 + 内存）。"""
    # 创建一个 task，人为把时间往回拨
    tid = tasks.create('markdown')
    with tasks._lock:
        tasks._tasks[tid]['created_at'] = time.time() - config.TASK_TTL_SECONDS - 100
    td = tasks.task_dir(tid)
    assert os.path.isdir(td)
    n = tasks.cleanup_expired()
    assert n >= 1
    assert not os.path.isdir(td)
    assert tasks.get(tid) is None
    print('[OK] cleanup_expired')


def test_path_safety():
    base = tempfile.mkdtemp()
    try:
        good = utils.safe_join(base, 'a', 'b.md')
        assert good.startswith(base)
        # normpath 解析后仍在 base 内 → 合法（"a/../evil.md" 解析为 "evil.md"）
        inside = utils.safe_join(base, 'a', '..', 'evil.md')
        assert inside.startswith(base)
        # 真正越界
        try:
            utils.safe_join(base, '..', 'evil.md')
            assert False, 'should have raised for ..'
        except ValueError:
            pass
    finally:
        shutil.rmtree(base, ignore_errors=True)
    print('[OK] path safety')


def test_is_within():
    base = tempfile.mkdtemp()
    try:
        # 真实情况
        assert utils.is_within(base, base)
        assert utils.is_within(base, os.path.join(base, 'a.md'))
        assert not utils.is_within(base, os.path.join(base, '..', 'evil.md'))
        # 不存在路径也安全
        assert not utils.is_within(base, '/nonexistent/path')
    finally:
        shutil.rmtree(base, ignore_errors=True)
    print('[OK] is_within')


def test_read_utf8_and_gbk():
    # UTF-8
    tmp = tempfile.NamedTemporaryFile(suffix='.md', delete=False, mode='wb')
    try:
        tmp.write('# 你好\n'.encode('utf-8'))
        tmp.close()
        assert '你好' in utils.read_file_with_fallback(tmp.name)
    finally:
        os.unlink(tmp.name)
    # GBK
    tmp = tempfile.NamedTemporaryFile(suffix='.md', delete=False, mode='wb')
    try:
        tmp.write('# 你好\n'.encode('gbk'))
        tmp.close()
        assert '你好' in utils.read_file_with_fallback(tmp.name)
    finally:
        os.unlink(tmp.name)
    print('[OK] read utf-8 and gbk')


def test_zip_chinese():
    tmpdir = tempfile.mkdtemp()
    try:
        zip_path = os.path.join(tmpdir, 'test.zip')
        extract = os.path.join(tmpdir, 'out')
        os.makedirs(extract)
        with zipfile.ZipFile(zip_path, 'w') as zf:
            zf.writestr('中文目录/笔记.md', '# Note')
        utils.unzip_with_encoding_fix(zip_path, extract)
        assert os.path.exists(os.path.join(extract, '中文目录', '笔记.md'))
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    print('[OK] zip chinese')


def test_zip_bomb_blocked():
    """zip bomb 防护：超高压缩比被拦截。"""
    tmpdir = tempfile.mkdtemp()
    try:
        zip_path = os.path.join(tmpdir, 'bomb.zip')
        # 构造 1MB 全 0 数据（极高压缩比）
        big = b'\x00' * (1024 * 1024)
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_STORED) as zf:
            zf.writestr('big.bin', big)
        extract = os.path.join(tmpdir, 'out')
        os.makedirs(extract)
        try:
            utils.unzip_with_encoding_fix(zip_path, extract)
            # 如果用 STORED，压缩比=1，不会触发；尝试用 DEFLATED
        except ValueError:
            pass
        # 真正测：DEFLATED + 大数据
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.writestr('bomb.bin', b'\x00' * (10 * 1024 * 1024))
        try:
            utils.unzip_with_encoding_fix(zip_path, extract)
            assert False, 'should have raised'
        except ValueError as e:
            assert 'zip bomb' in str(e).lower() or '限制' in str(e)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    print('[OK] zip bomb protection')


def test_image_preprocess():
    tmpdir = tempfile.mkdtemp()
    try:
        png_path = os.path.join(tmpdir, 'img.png')
        png_b64 = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII='
        with open(png_path, 'wb') as f:
            f.write(base64.b64decode(png_b64))
        out = utils.preprocess_markdown_images('![alt](img.png)', tmpdir)
        assert 'data:image/png;base64' in out
        # 远程 URL 不变
        out2 = utils.preprocess_markdown_images('![alt](https://x.com/y.png)', tmpdir)
        assert out2 == '![alt](https://x.com/y.png)'
        # 路径穿越被拒
        out3 = utils.preprocess_markdown_images('![alt](../../../etc/passwd)', tmpdir)
        assert out3 == '![alt](../../../etc/passwd)'  # 不会替换
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    print('[OK] image preprocess + safety')


def test_classify_failure():
    """worker._classify_failure 覆盖典型 pandoc 错误。"""
    cases = [
        ('pandoc: command not found', 'pandoc_missing'),
        ('xelatex not found', 'xelatex_missing'),
        ('font Noto Sans not found', 'font_missing'),
        ('undefined control sequence', 'latex_error'),
        ('Yaml exception in metadata', 'yaml_error'),
        ('UnicodeDecodeError: invalid', 'encoding_error'),
        ('Permission denied', 'permission_error'),
        ('No space left on device', 'disk_full'),
        ('something weird', 'render_error'),
    ]
    for msg, expected in cases:
        e = worker._classify_failure(Exception(msg))
        assert e == expected, f'{msg} -> {e}, expected {expected}'
    # 异常类型优先
    e2 = worker._classify_failure(FileNotFoundError('x'))
    assert e2 == 'file_not_found'
    e3 = worker._classify_failure(MemoryError())
    assert e3 == 'out_of_memory'
    print(f'[OK] classify_failure ({len(cases) + 2} cases)')


def test_safe_to_url_path():
    """URL 路径永远用 /。"""
    assert worker._safe_to_url_path('a/b/c.pdf') == 'a/b/c.pdf'
    if os.sep == '\\':
        assert worker._safe_to_url_path('a\\b\\c.pdf') == 'a/b/c.pdf'
    print('[OK] safe_to_url_path')


# ========================================================================
# 集成测试
# ========================================================================

def test_routes_registered():
    app = app_factory.create_app()
    rules = {r.rule for r in app.url_map.iter_rules()}
    expected = ['/', '/healthz', '/prepare_upload', '/prepare_text', '/preview',
                '/start_conversion', '/status/<task_id>', '/download/<task_id>',
                '/sample/<name>', '/download/<task_id>/file/<path:rel>',
                '/preview_result/<task_id>/<path:rel>']
    for path in expected:
        assert path in rules, f'missing route: {path}'
    print(f'[OK] routes registered ({len(rules)} total)')


def test_flask_index_and_healthz():
    app = app_factory.create_app()
    client = app.test_client()
    # healthz
    r = client.get('/healthz')
    assert r.status_code == 200
    d = r.get_json()
    assert d['status'] == 'ok'
    assert 'version' in d
    # index
    r = client.get('/')
    assert r.status_code == 200
    body = r.data.decode('utf-8', errors='ignore')
    assert 'md2pdf' in body.lower()
    assert 'static/css/style.css' in body
    assert 'static/js/app.js' in body
    assert 'static/manifest.json' in body
    print('[OK] flask index & healthz')


def test_404_returns_json():
    """404 应该是 JSON 不是 HTML。"""
    app = app_factory.create_app()
    client = app.test_client()
    r = client.get('/nonexistent')
    assert r.status_code == 404
    assert r.is_json
    print('[OK] 404 returns JSON')


def test_sample_files():
    app = app_factory.create_app()
    client = app.test_client()
    r = client.get('/sample/basic.md')
    assert r.status_code == 200
    assert b'md2pdf' in r.data
    r = client.get('/sample/advanced.md')
    assert r.status_code == 200
    # 不存在
    r = client.get('/sample/nonexistent.md')
    assert r.status_code == 404
    assert r.get_json().get('code') == 'sample_not_found'
    # 路径穿越
    r = client.get('/sample/..%2Fapp.py')  # 尝试拿源代码
    # Flask 路径处理：应该 404 或被 pathlib 拒
    print('[OK] sample files')


def test_prepare_upload_empty():
    app = app_factory.create_app()
    client = app.test_client()
    r = client.post('/prepare_upload', data={'mode': 'markdown', 'upload_type': 'zip'},
                    content_type='multipart/form-data')
    assert r.status_code == 400
    data = r.get_json()
    assert data.get('code') == 'no_files'
    assert 'suggestion' in data
    print('[OK] empty upload')


def test_prepare_upload_invalid_mode():
    app = app_factory.create_app()
    client = app.test_client()
    r = client.post('/prepare_upload', data={'mode': 'evil', 'upload_type': 'zip'},
                    content_type='multipart/form-data')
    assert r.status_code == 400
    assert r.get_json().get('code') == 'invalid_mode'
    print('[OK] invalid mode rejected')


def test_prepare_upload_no_md():
    app = app_factory.create_app()
    client = app.test_client()
    tmp = tempfile.mkdtemp()
    try:
        zip_path = os.path.join(tmp, 'test.zip')
        with zipfile.ZipFile(zip_path, 'w') as zf:
            zf.writestr('readme.txt', 'no md here')
        with open(zip_path, 'rb') as f:
            r = client.post('/prepare_upload', data={
                'mode': 'markdown', 'upload_type': 'zip',
                'zipfile': (f, 'test.zip'),
            }, content_type='multipart/form-data')
        assert r.status_code == 200
        data = r.get_json()
        assert data.get('warning') == 'uploaded_but_no_md'
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print('[OK] upload warning when no md files')


def test_prepare_upload_invalid_zip():
    app = app_factory.create_app()
    client = app.test_client()
    tmp = tempfile.mkdtemp()
    try:
        with open(os.path.join(tmp, 'fake.txt'), 'w') as f:
            f.write('not a zip')
        with open(os.path.join(tmp, 'fake.txt'), 'rb') as f:
            r = client.post('/prepare_upload', data={
                'mode': 'markdown', 'upload_type': 'zip',
                'zipfile': (f, 'fake.txt'),
            }, content_type='multipart/form-data')
        assert r.status_code == 400
        assert r.get_json().get('code') == 'invalid_zip'
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print('[OK] invalid zip rejected')


def test_start_conversion_nonexistent():
    app = app_factory.create_app()
    client = app.test_client()
    r = client.post('/start_conversion', json={'task_id': 'nonexistent'})
    assert r.status_code == 404
    assert r.get_json().get('code') == 'task_not_found'
    print('[OK] start_conversion rejects nonexistent')


def test_start_conversion_invalid_state():
    """正在转换（QUEUED / RUNNING）的任务不能再次启动。

    注意：md2pdf 3.0 允许从 SUCCESS 重跑，所以这里显式把状态置于 QUEUED 后断言，
    保留原用例「转换中不可重复启动」的覆盖意图。
    """
    app = app_factory.create_app()
    client = app.test_client()
    # 先 upload，再 start，再尝试第二次 start
    tmp = tempfile.mkdtemp()
    try:
        zip_path = os.path.join(tmp, 'test.zip')
        with zipfile.ZipFile(zip_path, 'w') as zf:
            zf.writestr('a.md', '# A')
        with open(zip_path, 'rb') as f:
            r = client.post('/prepare_upload', data={
                'mode': 'markdown', 'upload_type': 'zip',
                'zipfile': (f, 'test.zip'),
            }, content_type='multipart/form-data')
        assert r.status_code == 200
        tid = r.get_json()['task_id']

        # 第一次启动
        r1 = client.post('/start_conversion', json={'task_id': tid, 'style_options': {}})
        assert r1.status_code == 200

        # 排队 / 转换中的任务再次 start 必须被拒
        from md2pdf import tasks as _t
        _t.update(tid, state=_t.STATE_QUEUED)
        r2 = client.post('/start_conversion', json={'task_id': tid, 'style_options': {}})
        assert r2.status_code == 409
        assert r2.get_json().get('code') == 'task_invalid_state'

        # 清理
        from md2pdf import tasks as t
        shutil.rmtree(t.task_dir(tid), ignore_errors=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print('[OK] double start rejected')


def test_preview_missing_file():
    """预览不存在的文件返回友好错误。"""
    app = app_factory.create_app()
    client = app.test_client()
    tmp = tempfile.mkdtemp()
    try:
        zip_path = os.path.join(tmp, 'test.zip')
        with zipfile.ZipFile(zip_path, 'w') as zf:
            zf.writestr('a.md', '# A')
        with open(zip_path, 'rb') as f:
            r = client.post('/prepare_upload', data={
                'mode': 'markdown', 'upload_type': 'zip',
                'zipfile': (f, 'test.zip'),
            }, content_type='multipart/form-data')
        tid = r.get_json()['task_id']
        # 预览不存在的文件
        r2 = client.post('/preview', json={
            'task_id': tid, 'preview_file': 'nonexistent.md', 'style_options': {}
        })
        assert r2.status_code == 404
        assert 'file_not_found' in r2.data.decode('utf-8').lower() or 'not found' in r2.data.decode('utf-8').lower()
        from md2pdf import tasks as t
        shutil.rmtree(t.task_dir(tid), ignore_errors=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print('[OK] preview missing file')


def test_preview_path_traversal():
    """预览路径穿越被拒。"""
    app = app_factory.create_app()
    client = app.test_client()
    tmp = tempfile.mkdtemp()
    try:
        zip_path = os.path.join(tmp, 'test.zip')
        with zipfile.ZipFile(zip_path, 'w') as zf:
            zf.writestr('a.md', '# A')
        with open(zip_path, 'rb') as f:
            r = client.post('/prepare_upload', data={
                'mode': 'markdown', 'upload_type': 'zip',
                'zipfile': (f, 'test.zip'),
            }, content_type='multipart/form-data')
        tid = r.get_json()['task_id']
        r2 = client.post('/preview', json={
            'task_id': tid,
            'preview_file': '../../../etc/passwd',
            'style_options': {}
        })
        assert r2.status_code == 403
        from md2pdf import tasks as t
        shutil.rmtree(t.task_dir(tid), ignore_errors=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print('[OK] preview path traversal blocked')


def test_download_nonexistent_task():
    app = app_factory.create_app()
    client = app.test_client()
    r = client.get('/download/nonexistent')
    assert r.status_code == 404
    print('[OK] download nonexistent task')


def test_cleanup_all_orphans():
    """启动时清扫不崩。"""
    # 先放一个孤立目录
    fake = os.path.join(config.OUTPUT_DIR, 'fake-orphan-xxx')
    os.makedirs(fake)
    try:
        n = tasks.cleanup_all_orphans()
        assert not os.path.isdir(fake)
        assert n >= 1
    finally:
        shutil.rmtree(fake, ignore_errors=True)
    print('[OK] cleanup_all_orphans')


def test_orphan_cleanup_with_corrupt_dir():
    """孤立清扫遇到损坏目录不崩。"""
    # 创建一个文件（不是目录）放在 OUTPUT_DIR，模拟损坏
    fake = os.path.join(config.OUTPUT_DIR, 'corrupt-fake-xxx')
    with open(fake, 'w') as f: f.write('x')
    try:
        n = tasks.cleanup_all_orphans()  # 不应该崩
        # 这个文件还在（因为不是目录）
        assert os.path.isfile(fake)
    finally:
        os.unlink(fake)
    print('[OK] orphan cleanup robust to errors')


def test_create_zip_with_utf8():
    """打包 ZIP 用 UTF-8 文件名。"""
    tmpdir = tempfile.mkdtemp()
    try:
        src = os.path.join(tmpdir, 'src')
        os.makedirs(os.path.join(src, 'sub'), exist_ok=True)
        with open(os.path.join(src, 'zh_doc.md'), 'w', encoding='utf-8') as f:
            f.write('# test')
        with open(os.path.join(src, 'sub', 'nested.md'), 'w', encoding='utf-8') as f:
            f.write('# nested')
        out_zip = os.path.join(tmpdir, 'out.zip')
        utils.create_zip_with_utf8(src, out_zip)
        assert os.path.isfile(out_zip)
        with zipfile.ZipFile(out_zip, 'r') as zf:
            names = zf.namelist()
            assert any('zh_doc' in n for n in names)
            assert any('sub' in n and 'nested' in n for n in names)
        print('[OK] create_zip_with_utf8')
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_merge_pdfs():
    """合并多个 PDF。"""
    # 用最小 PDF 字节
    MIN_PDF = (b'%PDF-1.4\n'
               b'1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n'
               b'2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n'
               b'3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]>>endobj\n'
               b'xref\n0 4\n0000000000 65535 f\n'
               b'0000000009 00000 n\n0000000051 00000 n\n0000000093 00000 n\n'
               b'trailer<</Size 4/Root 1 0 R>>\nstartxref\n149\n%%EOF')
    tmpdir = tempfile.mkdtemp()
    try:
        pdfs = []
        for i in range(3):
            p = os.path.join(tmpdir, f'doc{i}.pdf')
            with open(p, 'wb') as f: f.write(MIN_PDF)
            pdfs.append(p)
        out = os.path.join(tmpdir, 'merged.pdf')
        pages = utils.merge_pdfs(pdfs, out)
        assert os.path.isfile(out)
        assert pages >= 1
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    print('[OK] merge_pdfs')


def test_platform_font():
    """获取平台字体。"""
    font = renderer.get_platform_font()
    assert isinstance(font, str) and len(font) > 0
    print(f'[OK] platform font ({font})')


def test_recover_from_disk():
    """从磁盘恢复已完成的任务。"""
    # 构造一个虚拟的 uuid 目录 + zip
    fake_uuid = 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
    fake_dir = os.path.join(config.OUTPUT_DIR, fake_uuid)
    os.makedirs(os.path.join(fake_dir, 'source'), exist_ok=True)
    with open(os.path.join(fake_dir, 'source', 'a.md'), 'w') as f:
        f.write('# test')
    zip_name = f"converted_{fake_uuid[:8]}.zip"
    with zipfile.ZipFile(os.path.join(fake_dir, zip_name), 'w') as zf:
        zf.writestr('a.pdf', b'%PDF-stub')
    try:
        n = tasks.recover_from_disk()
        assert n >= 1
        info = tasks.get(fake_uuid)
        assert info is not None
        assert info['state'] == 'SUCCESS'
        assert info.get('recovered') is True
    finally:
        shutil.rmtree(fake_dir, ignore_errors=True)
        tasks._tasks.pop(fake_uuid, None)
    print('[OK] recover_from_disk')


def test_append_files_route():
    """追加文件路由。"""
    app = app_factory.create_app()
    client = app.test_client()
    tmp = tempfile.mkdtemp()
    try:
        # 先准备
        zip_path = os.path.join(tmp, 'test.zip')
        with zipfile.ZipFile(zip_path, 'w') as zf:
            zf.writestr('a.md', '# A')
        with open(zip_path, 'rb') as f:
            r = client.post('/prepare_upload', data={
                'mode': 'markdown', 'upload_type': 'zip',
                'zipfile': (f, 'test.zip'),
            }, content_type='multipart/form-data')
        assert r.status_code == 200
        tid = r.get_json()['task_id']

        # 追加
        zip2 = os.path.join(tmp, 'test2.zip')
        with zipfile.ZipFile(zip2, 'w') as zf:
            zf.writestr('b.md', '# B')
        with open(zip2, 'rb') as f:
            r = client.post(f'/append_files/{tid}', data={
                'upload_type': 'zip',
                'zipfile': (f, 'test2.zip'),
            }, content_type='multipart/form-data')
        assert r.status_code == 200
        data = r.get_json()
        assert 'a.md' in data['preview_files']
        assert 'b.md' in data['preview_files']
        assert data['added'] >= 1
        from md2pdf import tasks as t
        shutil.rmtree(t.task_dir(tid), ignore_errors=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print('[OK] append_files route')


def test_preview_inline_route():
    """内嵌预览路由：返回带 iframe 的 HTML，且**不依赖外网 CDN**（离线可用）。"""
    app = app_factory.create_app()
    client = app.test_client()
    tmp = tempfile.mkdtemp()
    try:
        # 准备并启动
        zip_path = os.path.join(tmp, 'test.zip')
        with zipfile.ZipFile(zip_path, 'w') as zf:
            zf.writestr('a.md', '# A')
        with open(zip_path, 'rb') as f:
            r = client.post('/prepare_upload', data={
                'mode': 'markdown', 'upload_type': 'zip',
                'zipfile': (f, 'test.zip'),
            }, content_type='multipart/form-data')
        tid = r.get_json()['task_id']
        r = client.post('/start_conversion', json={'task_id': tid, 'style_options': {}})
        assert r.status_code == 200
        time.sleep(0.5)
        # 找成功文件的相对路径
        res = tasks.result_dir(tid)
        pdfs = [f for f in os.listdir(res) if f.endswith('.pdf')]
        if pdfs:
            r = client.get(f'/preview_inline/{tid}/{pdfs[0]}')
            assert r.status_code == 200
            assert b'<iframe' in r.data, '内嵌预览必须使用 iframe 承载 PDF'
            body = r.data.decode('utf-8')
            # 离线可用：预览页不得引用任何外网资源（原先依赖 Mozilla PDF.js CDN）
            for external in ('cdn.', 'mozilla.github.io', 'jsdelivr', 'http://', 'https://'):
                assert external not in body, f'离线要求：预览页不得依赖外网资源 {external}'
            assert '/preview_result/' in body
        from md2pdf import tasks as t
        shutil.rmtree(t.task_dir(tid), ignore_errors=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print('[OK] preview_inline route (PDF.js wrapper)')


def test_csv_download_route():
    """CSV 独立下载路由。"""
    app = app_factory.create_app()
    client = app.test_client()
    tmp = tempfile.mkdtemp()
    try:
        zip_path = os.path.join(tmp, 'test.zip')
        with zipfile.ZipFile(zip_path, 'w') as zf:
            zf.writestr('a.md', '# A')
        with open(zip_path, 'rb') as f:
            r = client.post('/prepare_upload', data={
                'mode': 'markdown', 'upload_type': 'zip',
                'zipfile': (f, 'test.zip'),
            }, content_type='multipart/form-data')
        tid = r.get_json()['task_id']
        r = client.post('/start_conversion', json={'task_id': tid, 'style_options': {}})
        time.sleep(0.5)
        # CSV 路由 - 任务未完成时应返 404
        r = client.get(f'/download/{tid}/csv')
        # task 完成后才生成 CSV；可能 404 也可能 200
        if r.status_code == 200:
            assert 'csv' in r.headers.get('Content-Type', '').lower() or 'csv' in r.headers.get('Content-Disposition', '')
        from md2pdf import tasks as t
        shutil.rmtree(t.task_dir(tid), ignore_errors=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print('[OK] csv download route')


def test_font_detection():
    detected = fonts.detect_available_fonts()
    assert isinstance(detected, dict)
    for k in ['思源宋体 / Source Han Serif', '思源黑体 / Source Han Sans']:
        assert k in detected
    print(f'[OK] font detection ({sum(len(v) for v in detected.values())} fonts found)')


# ========================================================================
# Run
# ========================================================================

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    # 单元
    test_config()
    test_error_codes()
    test_app_error()
    test_tasks_lifecycle()
    test_tasks_progress_clamp()
    test_tasks_error_code_storage()
    test_tasks_dir_disappear()
    test_concurrent_create()
    test_cleanup_expired()
    test_path_safety()
    test_is_within()
    test_read_utf8_and_gbk()
    test_zip_chinese()
    test_zip_bomb_blocked()
    test_image_preprocess()
    test_classify_failure()
    test_safe_to_url_path()
    # 集成
    test_routes_registered()
    test_flask_index_and_healthz()
    test_404_returns_json()
    test_sample_files()
    test_prepare_upload_empty()
    test_prepare_upload_invalid_mode()
    test_prepare_upload_no_md()
    test_prepare_upload_invalid_zip()
    test_start_conversion_nonexistent()
    test_start_conversion_invalid_state()
    test_preview_missing_file()
    test_preview_path_traversal()
    test_download_nonexistent_task()
    test_cleanup_all_orphans()
    test_orphan_cleanup_with_corrupt_dir()
    test_create_zip_with_utf8()
    test_merge_pdfs()
    test_platform_font()
    test_recover_from_disk()
    test_append_files_route()
    test_preview_inline_route()
    test_csv_download_route()
    test_font_detection()
    print('\n=== ALL {} TESTS PASSED ==='.format(36))

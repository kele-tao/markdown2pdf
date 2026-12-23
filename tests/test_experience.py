"""体验增强测试：粘贴 Markdown 建任务、直接选文件上传、历史预览入口、i18n 完整性。"""
import io
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from md2pdf import app_factory, routes, tasks

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _app():
    return app_factory.create_app(start_workers=False)


def _cleanup(task_ids):
    for tid in task_ids:
        try:
            tasks.delete_task(tid)
        except Exception:
            pass


# ======================================================================
# 粘贴 Markdown（/prepare_text）
# ======================================================================

def test_prepare_text_creates_task_and_writes_file():
    app = _app()
    client = app.test_client()
    content = '# 粘贴标题\n\n公式 $E=mc^2$\n\n| A | B |\n|---|---|\n| 1 | 2 |\n'
    r = client.post('/prepare_text', json={'content': content, 'filename': '我的笔记'})
    assert r.status_code == 200, r.data
    data = r.get_json()
    tid = data['task_id']
    try:
        assert data['filename'] == '我的笔记.md'
        assert data['preview_files'] == ['我的笔记.md']
        assert tasks.get(tid)['state'] == tasks.STATE_READY
        src = os.path.join(tasks.source_dir(tid), '我的笔记.md')
        with open(src, encoding='utf-8') as f:
            assert f.read() == content
    finally:
        _cleanup([tid])


def test_prepare_text_default_name_and_subdir():
    app = _app()
    client = app.test_client()
    tids = []
    try:
        r = client.post('/prepare_text', json={'content': '# 无文件名'})
        assert r.status_code == 200
        d = r.get_json()
        tids.append(d['task_id'])
        assert d['preview_files'] == ['document.md']

        r = client.post('/prepare_text', json={'content': '# 子目录', 'filename': 'docs/intro'})
        assert r.status_code == 200
        d = r.get_json()
        tids.append(d['task_id'])
        assert d['preview_files'] == ['docs/intro.md']
        assert os.path.isfile(os.path.join(tasks.source_dir(d['task_id']), 'docs', 'intro.md'))

        # 目录穿越文件名一律拒绝
        for bad in ('../../evil.md', 'a/../../evil.md', '/etc/passwd', 'C:\\evil.md'):
            r = client.post('/prepare_text', json={'content': 'x', 'filename': bad})
            assert r.status_code == 400, bad
            assert r.get_json()['code'] == 'path_traversal'
    finally:
        _cleanup(tids)


def test_prepare_text_rejects_empty_and_word_mode():
    app = _app()
    client = app.test_client()
    for content in ('', '   \n\t ', None, 123):
        r = client.post('/prepare_text', json={'content': content})
        assert r.status_code == 400
        body = r.get_json()
        assert body['code'] == 'empty_content'
        assert body['suggestion']
    r = client.post('/prepare_text', json={'content': '# x', 'mode': 'word'})
    assert r.status_code == 400
    assert r.get_json()['code'] == 'invalid_mode'


def test_prepare_text_rejects_oversize(monkeypatch):
    app = _app()
    client = app.test_client()
    monkeypatch.setattr(routes, 'MAX_PASTE_BYTES', 64)
    r = client.post('/prepare_text', json={'content': 'x' * 200})
    assert r.status_code == 413
    body = r.get_json()
    assert body['code'] == 'file_too_large'
    assert '64' in body['message'] or 'KB' in body['message']


def test_prepare_text_strips_nul_and_previews_pdf():
    """粘贴建任务后可直接走真实预览链路（Chromium 产出 PDF）。"""
    app = _app()
    client = app.test_client()
    r = client.post('/prepare_text', json={'content': '# 预览\n\nhello\x00 world\n', 'filename': 'p'})
    assert r.status_code == 200
    d = r.get_json()
    tid = d['task_id']
    try:
        with open(os.path.join(tasks.source_dir(tid), 'p.md'), encoding='utf-8') as f:
            assert '\x00' not in f.read()
        r = client.post('/preview', json={'task_id': tid, 'preview_file': 'p.md', 'style_options': {}})
        assert r.status_code == 200, r.data[:200]
        assert r.data[:4] == b'%PDF'
    finally:
        _cleanup([tid])


def test_routes_registered_experience():
    app = _app()
    rules = {r.rule for r in app.url_map.iter_rules()}
    assert '/prepare_text' in rules


# ======================================================================
# 直接选文件上传（upload_type=files）
# ======================================================================

def _files_upload(client, files, mode='markdown', upload_type='files'):
    data = {'mode': mode, 'upload_type': upload_type}
    data['files[]'] = [(io.BytesIO(content.encode('utf-8')), name) for name, content in files]
    return client.post('/prepare_upload', data=data, content_type='multipart/form-data')


def test_upload_files_type_without_zip():
    app = _app()
    client = app.test_client()
    r = _files_upload(client, [('one.md', '# One'), ('two.md', '# Two'), ('note.txt', 'skip')])
    assert r.status_code == 200, r.data
    d = r.get_json()
    try:
        assert sorted(d['preview_files']) == ['one.md', 'two.md']
    finally:
        _cleanup([d['task_id']])
    # 没有可处理文件 → 明确错误码
    r = _files_upload(client, [('note.txt', 'x')])
    assert r.status_code == 400
    assert r.get_json()['code'] == 'no_matching_files'
    # 无文件 → no_files
    r = client.post('/prepare_upload', data={'mode': 'markdown', 'upload_type': 'files'},
                    content_type='multipart/form-data')
    assert r.status_code == 400
    assert r.get_json()['code'] == 'no_files'


def test_upload_rejects_unknown_type_and_appends_files():
    app = _app()
    client = app.test_client()
    r = client.post('/prepare_upload', data={'mode': 'markdown', 'upload_type': 'ftp'},
                    content_type='multipart/form-data')
    assert r.status_code == 400
    assert r.get_json()['code'] == 'invalid_upload_type'

    r = _files_upload(client, [('a.md', '# A')])
    tid = r.get_json()['task_id']
    try:
        r = client.post(f'/append_files/{tid}', data={
            'upload_type': 'files',
            'files[]': [(io.BytesIO(b'# B'), 'b.md')],
        }, content_type='multipart/form-data')
        assert r.status_code == 200, r.data
        assert sorted(r.get_json()['preview_files']) == ['a.md', 'b.md']
    finally:
        _cleanup([tid])


# ======================================================================
# 历史任务预览入口
# ======================================================================

def test_history_api_exposes_preview_url():
    app = _app()
    client = app.test_client()
    with_preview = tasks.create('markdown', title='a')
    without = tasks.create('markdown', title='b')
    try:
        tasks.update(with_preview, state=tasks.STATE_SUCCESS, result_files=[
            {'name': 'a.md', 'status': 'failed', 'url': None, 'preview_url': None},
            {'name': 'a.pdf', 'status': 'success', 'url': '/download/x/file/a.pdf',
             'preview_url': '/preview_result/x/a.pdf'},
        ])
        data = client.get('/api/history').get_json()
        items = {item['id']: item for item in data['tasks']}
        assert items[with_preview]['preview_url'] == '/preview_result/x/a.pdf'
        assert items[without]['preview_url'] is None
    finally:
        _cleanup([with_preview, without])


# ======================================================================
# 静态资源 / i18n 完整性
# ======================================================================

def _i18n_dicts():
    src = open(os.path.join(ROOT, 'static', 'js', 'i18n.js'), encoding='utf-8').read()
    zh_start = src.index('zh: {')
    en_start = src.index('en: {', zh_start)
    end = src.index('\n};', en_start)
    key_re = re.compile(r"(?:^|,)\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*:\s*'", re.M)
    return {
        'zh': set(key_re.findall(src[zh_start:en_start])),
        'en': set(key_re.findall(src[en_start:end])),
    }


def test_i18n_zh_en_key_parity():
    keys = _i18n_dicts()
    assert keys['zh'], 'zh 词典解析为空'
    assert keys['zh'] == keys['en'], (
        '仅 zh: %s / 仅 en: %s' % (sorted(keys['zh'] - keys['en']), sorted(keys['en'] - keys['zh']))
    )


def test_i18n_template_keys_exist():
    keys = _i18n_dicts()
    used = set()
    for name in ('index.html', 'history.html'):
        html = open(os.path.join(ROOT, 'templates', name), encoding='utf-8').read()
        used |= set(re.findall(r'data-i18n(?:-ph)?="([^"]+)"', html))
    assert used
    missing_zh = sorted(k for k in used if k not in keys['zh'])
    missing_en = sorted(k for k in used if k not in keys['en'])
    assert not missing_zh and not missing_en, f'zh 缺 {missing_zh} / en 缺 {missing_en}'


def test_workbench_page_has_paste_panel_and_demo():
    app = _app()
    client = app.test_client()
    html = client.get('/').data.decode('utf-8')
    for marker in ('id="paste-panel"', 'id="paste-content"', 'id="paste-submit"',
                   'id="hero-demo"', 'value="files"', 'value="paste"', 'id="i-file"'):
        assert marker in html, f'index.html 缺少 {marker}'
    app_js = open(os.path.join(ROOT, 'static', 'js', 'app.js'), encoding='utf-8').read()
    assert '/prepare_text' in app_js

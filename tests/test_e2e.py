"""End-to-end test: full upload -> start -> poll -> download flow."""
import io
import os
import sys
import tempfile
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
    def write_pdf(self, **kw):
        # 真实一点：返回 1KB 的伪 PDF
        return b'%PDF-1.4\n' + b'x' * 1024


# pandoc 桩：返回包含我们传入文本的 HTML
def _stub_convert_text(source='', **kw):
    return f'<p>Converted: {source[:50]}</p>'

def _stub_convert_file(path, fmt, outputfile, **kw):
    with open(outputfile, 'wb') as f:
        f.write(b'%PDF-1.4\n' + b'x' * 2048)

make_stub('pypandoc', convert_text=_stub_convert_text, convert_file=_stub_convert_file, get_pandoc_version=lambda: '3.1')
make_stub('weasyprint', CSS=lambda string='': None, HTML=_HTML)
make_stub('pypdf', PdfReader=lambda f: type('R', (), {'pages': [1, 2, 3]})())

class _DF:
    def __init__(self, rows): self.rows = rows
    def to_csv(self, path, index=False, encoding=None):
        open(path, 'w', encoding=encoding or 'utf-8').write('header\nrow\n')
make_stub('pandas', DataFrame=_DF)


from md2pdf import tasks, app_factory
import time


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    app = app_factory.create_app()
    client = app.test_client()

    # 1. Prepare: upload a ZIP with two .md files
    tmp = tempfile.mkdtemp()
    zip_path = os.path.join(tmp, 'docs.zip')
    with zipfile.ZipFile(zip_path, 'w') as zf:
        zf.writestr('a.md', '# Doc A\nContent A')
        zf.writestr('b.md', '# Doc B\nContent B')

    with open(zip_path, 'rb') as f:
        r = client.post('/prepare_upload', data={
            'mode': 'markdown',
            'upload_type': 'zip',
            'zipfile': (f, 'docs.zip'),
        }, content_type='multipart/form-data')

    print(f'[1] prepare_upload: {r.status_code}')
    assert r.status_code == 200, r.data
    data = r.get_json()
    task_id = data['task_id']
    print(f'    task_id: {task_id}')
    print(f'    preview_files: {data["preview_files"]}')
    assert len(data['preview_files']) == 2

    # 2. Preview: generate PDF for first file
    r = client.post('/preview', json={
        'task_id': task_id,
        'preview_file': 'a.md',
        'style_options': {'font_family': 'serif', 'font_size': '12pt'},
    })
    print(f'[2] preview: {r.status_code}, size={len(r.data)} bytes')
    assert r.status_code == 200
    assert r.data[:4] == b'%PDF'

    # 3. Start conversion
    r = client.post('/start_conversion', json={
        'task_id': task_id,
        'style_options': {'font_family': 'serif', 'font_size': '12pt'},
    })
    print(f'[3] start_conversion: {r.status_code}')
    assert r.status_code == 200

    # 4. Poll until done (worker is thread, may take a moment)
    for i in range(20):
        r = client.get(f'/status/{task_id}')
        st = r.get_json()
        print(f'[4.{i}] status: state={st["state"]} progress={st["progress"]}% logs={len(st["logs"])}')
        if st['state'] in ('SUCCESS', 'FAILURE'):
            break
        time.sleep(0.3)
    assert st['state'] == 'SUCCESS', f'task did not succeed: {st}'

    # 5. Download
    r = client.get(f'/download/{task_id}')
    print(f'[5] download: {r.status_code}, size={len(r.data)} bytes')
    assert r.status_code == 200
    assert r.data[:2] == b'PK'  # ZIP

    print('\n=== E2E PASSED ===')

    # Cleanup
    import shutil
    shutil.rmtree(tasks.task_dir(task_id), ignore_errors=True)
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    main()

"""质量基线测试：真正产出 PDF 并做文本 / 结构断言（不是只看 status_code）。

覆盖 ai-docs/需求/01_md2pdf3.0商业版升级需求.md 第三节的每一条判据：
公式矢量、代码高亮多主题、宽表与跨页表头、分页控制、页眉页脚页码、中文字体、模板体系。
"""
import os
import re
import sys
import tempfile
import unicodedata

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _real_pypdf_reader():
    """取真实 pypdf.PdfReader（其它测试可能留下桩模块，这里做防御性恢复）。"""
    import importlib
    import sys as _sys
    mod = _sys.modules.get('pypdf')
    if mod is not None and not getattr(mod, '__file__', None):
        del _sys.modules['pypdf']
    mod = importlib.import_module('pypdf')
    if not getattr(mod, '__file__', None):
        raise RuntimeError('pypdf 被桩模块占用，无法做真实 PDF 断言')
    return importlib.reload(mod).PdfReader


from md2pdf import engine, themes
from md2pdf.markdown_render import render_markdown
from md2pdf.renderer import render_markdown_to_pdf, render_markdown_to_html


BT = '`' * 3


def _pdf_text(path):
    PdfReader = _real_pypdf_reader()
    with open(path, 'rb') as f:
        reader = PdfReader(f)
        return [(page.extract_text() or '') for page in reader.pages]


def _mediaboxes(path):
    PdfReader = _real_pypdf_reader()
    with open(path, 'rb') as f:
        reader = PdfReader(f)
        return [(float(p.mediabox.width), float(p.mediabox.height)) for p in reader.pages]


def _norm(text):
    """归一化提取文本：NFKC（兼容 CJK 异体字）+ 去空白。

    不同中文字体的 ToUnicode 表会让 pypdf 在汉字之间插入空格，或把
    汉字映射成 CJK 兼容表意文字（U+2Fxx），这属于提取层噪声，不是渲染缺陷。
    """
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', text or ''))


def _raw(path):
    return '\n'.join(_pdf_text(path))


MATH_DOC = '\n'.join([
    '# 公式章节',
    '',
    r'行内公式 $E=mc^2$ 与分式 $\frac{a}{b}$ 混排，另有 $\sqrt{x^2+y^2}$。',
    '',
    '独立公式：',
    '',
    r'$$\int_{0}^{1} x^{2}\,dx = \frac{1}{3}$$',
    '',
    '再来一个独立公式：',
    '',
    r'$$\sum_{i=1}^{n} i = \frac{n(n+1)}{2}$$',
    '',
    '# 第二章',
    '',
    '章节内容。',
    '',
])

CODE_DOC = '\n'.join([
    '# 代码',
    '',
    BT + 'python',
    'def greet(name: str) -> str:',
    '    """很长的文档字符串，用来测试长行自动换行，避免代码撑破页面。"""',
    '    return "你好, " + name',
    BT,
    '',
    BT + 'javascript',
    'const add = (a, b) => a + b; // 中文注释',
    BT,
    '',
])

WIDE_TABLE_DOC = '\n'.join(
    ['# 宽表格', '',
     '| 序号 | 名称 | 说明 |',
     '|------|------|------|']
    + ['| %d | 项目中文名称%d | 一段较长的中文说明文字，用于验证宽表不会溢出页面 |' % (i, i) for i in range(80)]
    + [''])

PAGINATION_DOC = '\n'.join(
    ['# 第一章 起始', '',
     '正文段落一。' * 12,
     '',
     '## 1.1 小节',
     '',
     '正文段落二。' * 12,
     '',
     '# 第二章 中间', '',
     '正文段落三。' * 12,
     '',
     '# 第三章 结尾', '',
     '正文段落四。' * 12,
     ''])


def _render(workdir, name, content, style):
    src = os.path.join(workdir, name + '.md')
    with open(src, 'w', encoding='utf-8') as f:
        f.write(content)
    out = os.path.join(workdir, name + '.pdf')
    render_markdown_to_pdf(src, style, out_path=out)
    return out


def _need_chromium():
    if engine.pick_engine() != 'chromium':
        pytest.skip('仅 Chromium 引擎执行 JavaScript 渲染公式')


# ======================================================================
# 0. 引擎选择
# ======================================================================

def test_engine_selection_prefers_chromium():
    status = engine.engine_status()
    assert status['markdown_engine'] in ('chromium', 'weasyprint', 'none')
    if status['chromium']['available']:
        assert status['markdown_engine'] == 'chromium', 'Chromium 可用时必须作为主引擎'
    else:
        assert 'playwright' in status['chromium']['hint'].lower() or status['weasyprint']['available']


def test_engine_status_has_all_keys():
    status = engine.engine_status()
    for key in ('markdown_engine', 'chromium', 'weasyprint', 'libreoffice', 'pandoc'):
        assert key in status
    assert isinstance(status['libreoffice']['available'], bool)
    assert status['libreoffice'].get('hint') is not None


# ======================================================================
# 1. 数学公式
# ======================================================================

def test_math_no_tex_source_in_pdf(tmp_path):
    _need_chromium()
    pdf = _render(str(tmp_path), 'math', MATH_DOC, {'theme': 'academic'})
    full = _raw(pdf)
    assert '$' not in full, '公式源码 $ 残留在 PDF 中'
    for tex_cmd in ('\\frac', '\\int', '\\sum', '\\sqrt'):
        assert tex_cmd not in full, '公式源码 %s 残留在 PDF 中' % tex_cmd
    # 公式确实被排成了字形（字母 / 数字以矢量文本出现）
    compact = re.sub(r'\s+', '', full)
    assert 'E=mc' in compact, '公式内容未出现在 PDF 文本中'
    assert 'mc2' in compact or 'E=mc2' in compact


def test_math_spans_rendered_in_html():
    body, _headings, stats = render_markdown(MATH_DOC, themes.resolve_style({'theme': 'academic'}))
    assert stats['math_count'] >= 4
    assert body.count('data-tex=') >= 4
    assert 'class="math-display"' in body
    assert 'class="math"' in body


# ======================================================================
# 2. 代码高亮
# ======================================================================

def test_code_highlight_multiple_colors():
    body, _h, stats = render_markdown(CODE_DOC, themes.resolve_style({'theme': 'tech'}))
    assert 'codehilite' in body
    classes = set(re.findall(r'class="([a-z]{1,4})"', body))
    assert len(classes) >= 2, '高亮颜色类过少: %s' % classes
    assert stats['code_blocks'] >= 2


def test_code_themes_light_and_dark_at_least_four():
    from md2pdf import code_themes
    lights = code_themes.light_themes()
    darks = code_themes.dark_themes()
    assert len(lights) >= 4
    assert len(darks) >= 4
    for tid in lights + darks:
        assert '.codehilite' in code_themes.build_css(tid)


def test_code_line_numbers_toggle():
    off, _h, _s = render_markdown(CODE_DOC, themes.resolve_style({'theme': 'tech', 'code_line_numbers': False}))
    on, _h2, _s2 = render_markdown(CODE_DOC, themes.resolve_style({'theme': 'tech', 'code_line_numbers': True}))
    assert 'linenos' not in off.lower()
    assert 'linenos' in on.lower()


def test_code_long_line_wraps():
    from md2pdf.layout import build_css
    css = build_css(themes.resolve_style({'theme': 'tech', 'code_wrap': True}))
    assert 'white-space: pre-wrap' in css
    css_nowrap = build_css(themes.resolve_style({'theme': 'tech', 'code_wrap': False}))
    assert 'white-space: pre' in css_nowrap


# ======================================================================
# 3. 表格
# ======================================================================

def test_wide_table_fits_a4(tmp_path):
    _need_chromium()
    pdf = _render(str(tmp_path), 'wide', WIDE_TABLE_DOC, {'theme': 'report'})
    for w, h in _mediaboxes(pdf):
        assert abs(w - 595.28) < 2 and abs(h - 841.89) < 2, '页面尺寸异常: %sx%s' % (w, h)
    texts = [_norm(t) for t in _pdf_text(pdf)]
    assert any('项目中文名称79' in t for t in texts), '宽表最后一行丢失'


def test_table_header_repeats_on_next_page(tmp_path):
    _need_chromium()
    pdf = _render(str(tmp_path), 'table-repeat', WIDE_TABLE_DOC, {'theme': 'report'})
    texts = [_norm(t) for t in _pdf_text(pdf)]
    assert len(texts) >= 2, '样例未能产生跨页表格'
    pages_with_header = [i for i, t in enumerate(texts) if '序号' in t and '说明' in t]
    assert len(pages_with_header) >= 2, '表头未在第二页重复: %s' % pages_with_header


# ======================================================================
# 4. 分页控制
# ======================================================================

def test_h1_page_break_toggle_changes_page_count(tmp_path):
    _need_chromium()
    plain = _render(str(tmp_path), 'pagebreak-off', PAGINATION_DOC,
                    {'theme': 'report', 'h1_page_break': False})
    broken = _render(str(tmp_path), 'pagebreak-on', PAGINATION_DOC,
                     {'theme': 'report', 'h1_page_break': True})
    assert len(_pdf_text(broken)) > len(_pdf_text(plain)), '开启 H1 分页后应当产生更多页'


def test_heading_orphan_and_block_split_css():
    from md2pdf.layout import build_css
    css = build_css(themes.resolve_style({'theme': 'report'}))
    assert 'break-after: avoid' in css, '标题不能孤立在页尾'
    assert 'break-inside: avoid' in css, '代码块/图片不能被切断'


# ======================================================================
# 5. 页眉页脚 + 页码
# ======================================================================

def test_header_footer_and_page_numbers(tmp_path):
    _need_chromium()
    style = {'theme': 'report', 'header_text': '公司机密文件', 'footer_text': '内部资料',
             'show_page_number': True, 'page_number_format': '{page} / {total}'}
    pdf = _render(str(tmp_path), 'hf', PAGINATION_DOC, style)
    texts = [_norm(t) for t in _pdf_text(pdf)]
    total = len(texts)
    assert total >= 2
    for idx, text in enumerate(texts, start=1):
        assert '公司机密文件' in text, '第 %d 页缺少页眉' % idx
        assert ('%d/%d' % (idx, total)) in text, '第 %d 页页码不正确（期望 %d/%d）' % (idx, idx, total)
    assert '{page}' not in ''.join(texts)


def test_page_number_can_be_disabled(tmp_path):
    _need_chromium()
    style = {'theme': 'report', 'show_page_number': False, 'header_text': ''}
    pdf = _render(str(tmp_path), 'no-pn', PAGINATION_DOC, style)
    texts = [_norm(t) for t in _pdf_text(pdf)]
    total = len(texts)
    for idx, text in enumerate(texts, start=1):
        assert ('%d/%d' % (idx, total)) not in text, '关闭页码后仍出现页码'


# ======================================================================
# 6. 中文字体
# ======================================================================

def test_chinese_text_rendered(tmp_path):
    _need_chromium()
    pdf = _render(str(tmp_path), 'cjk', '# 中文标题测试\n\n这是一段中文正文，包含标点，以及 English mixed in.\n',
                  {'theme': 'classic'})
    text = _norm('\n'.join(_pdf_text(pdf)))
    assert '中文标题测试' in text, '中文标题提取异常: %r' % text
    assert 'English' in text
    assert '标点' in text


# ======================================================================
# 7. 模板体系
# ======================================================================

def test_five_builtin_themes():
    items = themes.list_themes()
    builtin = [t for t in items if t['builtin']]
    assert len(builtin) >= 4
    ids = {t['id'] for t in builtin}
    for expected in ('academic', 'report', 'tech', 'minimal'):
        assert expected in ids
    for t in builtin:
        style = themes.resolve_style({'theme': t['id']})
        assert style['font_size'] and style['page_margin']


def test_theme_style_override():
    style = themes.resolve_style({'theme': 'academic', 'font_size': '14pt', 'page_margin': '3cm'})
    assert style['font_size'] == '14pt'
    assert style['page_margin'] == '3cm'
    assert style['auto_toc'] is True


def test_custom_theme_roundtrip():
    payload = {'id': 'pytest_custom', 'label': {'zh': '测试模板', 'en': 'Test'},
               'style': {'font_size': '13pt'}, 'css': 'h1{color:#123456}'}
    saved = themes.save_user_theme(payload)
    try:
        assert saved['id'] == 'pytest_custom'
        assert 'pytest_custom' in {t['id'] for t in themes.list_themes()}
        assert themes.resolve_style({'theme': 'pytest_custom'})['font_size'] == '13pt'
    finally:
        themes.delete_user_theme('pytest_custom')
    assert 'pytest_custom' not in {t['id'] for t in themes.list_themes()}


def test_custom_theme_rejects_bad_id():
    with pytest.raises(ValueError):
        themes.save_user_theme({'id': 'Bad ID!'})
    with pytest.raises(ValueError):
        themes.save_user_theme({'id': 'academic'})


# ======================================================================
# 8. 目录 / 水印 / HTML 文档
# ======================================================================

def test_toc_generated_with_page_numbers(tmp_path):
    _need_chromium()
    pdf = _render(str(tmp_path), 'toc', PAGINATION_DOC, {'theme': 'academic', 'auto_toc': True})
    texts = [_norm(t) for t in _pdf_text(pdf)]
    first = texts[0]
    assert '目录' in first
    for name in ('第一章', '第二章', '第三章'):
        assert name in first, '目录缺少 %s' % name
    assert re.search(r'第[一二三]章[^\d]*\d', first), '目录缺少页码: %s' % first[:200]


def test_watermark_in_pdf(tmp_path):
    _need_chromium()
    pdf = _render(str(tmp_path), 'wm', PAGINATION_DOC,
                  {'theme': 'report', 'watermark_text': '内部资料', 'watermark_opacity': 0.1})
    full = _norm('\n'.join(_pdf_text(pdf)))
    assert '内部资料' in full


def test_markdown_to_html_returns_document():
    src = tempfile.NamedTemporaryFile('w', suffix='.md', delete=False, encoding='utf-8')
    src.write('# 标题\n\n正文 $x^2$\n')
    src.close()
    try:
        info = render_markdown_to_html(src.name, {'theme': 'classic'})
        assert info['html'].startswith('<!DOCTYPE html>')
        assert 'katex' in info['html']
        assert info['stats']['math_count'] == 1
    finally:
        os.unlink(src.name)

"""Markdown → HTML 片段。

设计要点：
- 数学公式不在正则里硬替换成源码，而是先抽成占位 token，渲染完再由浏览器端 KaTeX
  真正排出矢量字形（PDF 里不会残留 $ / \\frac）。
- 代码块用 Pygments 生成真实高亮 DOM（离线，无 CDN），支持行号与长行换行。
- 表格统一包一层 .table-wrap，配合 CSS 实现宽表自适应与跨页表头重复。
"""
import html
import logging
import re
from typing import Dict, List, Tuple

from markdown_it import MarkdownIt
from mdit_py_plugins.anchors import anchors_plugin
from mdit_py_plugins.deflist import deflist_plugin
from mdit_py_plugins.footnote import footnote_plugin
from mdit_py_plugins.tasklists import tasklists_plugin
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound

from .code_themes import pygments_style

log = logging.getLogger(__name__)

MATH_TOKEN_RE = re.compile(r'@@MD2PDFMATH(\d+)@@')
_FENCE_RE = re.compile(r'^(?P<fence>`{3,}|~{3,})(?P<info>[^\n]*)\n(?P<body>.*?)(?P=fence)[ \t]*$',
                       re.S | re.M)
_INLINE_CODE_RE = re.compile(r'`[^`\n]*`')
_DISPLAY_MATH_RE = re.compile(r'\$\$(?P<tex>.+?)\$\$', re.S)
_INLINE_MATH_RE = re.compile(r'(?<!\$)\$(?P<tex>[^\$\n]+?)(?<!\\)\$(?!\$)')


class MathExtractor:
    """把 Markdown 里的公式抽成占位 token，避免被 Markdown 语法破坏。"""

    def __init__(self) -> None:
        self.items: List[dict] = []

    def _add(self, tex: str, display: bool) -> str:
        self.items.append({'tex': tex.strip(), 'display': display})
        return f'@@MD2PDFMATH{len(self.items) - 1}@@'

    def _replace_in_text(self, text: str) -> str:
        # 先保护行内代码，避免 $ 被误判
        codes: List[str] = []

        def _stash(m: re.Match) -> str:
            codes.append(m.group(0))
            return f'@@MD2PDFCODE{len(codes) - 1}@@'

        text = _INLINE_CODE_RE.sub(_stash, text)
        text = _DISPLAY_MATH_RE.sub(lambda m: self._add(m.group('tex'), True), text)
        text = _INLINE_MATH_RE.sub(lambda m: self._add(m.group('tex'), False), text)
        for i, code in enumerate(codes):
            text = text.replace(f'@@MD2PDFCODE{i}@@', code)
        return text

    def extract(self, source: str) -> str:
        out: List[str] = []
        pos = 0
        for m in _FENCE_RE.finditer(source):
            out.append(self._replace_in_text(source[pos:m.start()]))
            out.append(m.group(0))
            pos = m.end()
        out.append(self._replace_in_text(source[pos:]))
        return ''.join(out)


def _render_math(token: str, index: int, items: List[dict]) -> str:
    item = items[index]
    tex = html.escape(item['tex'], quote=True)
    if item['display']:
        return f'<div class="math-display" data-tex="{tex}"></div>'
    return f'<span class="math" data-tex="{tex}"></span>'


def _extract_headings(tokens, depth: int) -> List[dict]:
    headings = []
    for i, token in enumerate(tokens):
        if token.type != 'heading_open':
            continue
        level = int(token.tag[1])
        if level > depth:
            continue
        inline = tokens[i + 1] if i + 1 < len(tokens) else None
        text = inline.content if inline is not None and inline.type == 'inline' else ''
        tid = token.attrGet('id') or ''
        headings.append({'level': level, 'text': text.strip(), 'id': tid})
    return headings


def make_md(style: dict) -> MarkdownIt:
    """按样式构建 MarkdownIt 实例（fence 渲染闭包捕获主题）。"""
    prefer_dark = bool(style.get('code_dark'))
    highlight_style = pygments_style(style.get('code_theme', 'github'), prefer_dark)
    show_linenos = bool(style.get('code_line_numbers'))
    wrap_code = bool(style.get('code_wrap', True))

    md = (
        MarkdownIt('commonmark', {'html': True, 'linkify': True, 'typographer': False})
        .enable('table')
        .enable('strikethrough')
        .enable('linkify')
    )
    md.use(footnote_plugin)
    md.use(tasklists_plugin, enabled=True)
    md.use(deflist_plugin)
    md.use(anchors_plugin, min_level=1, max_level=6, slug_func=_slugify)

    def _fence(_renderer, tokens, idx, options, env):
        token = tokens[idx]
        info = (token.info or '').strip()
        lang = info.split()[0] if info else ''
        code = token.content
        if not code.strip():
            return ''
        try:
            lexer = get_lexer_by_name(lang) if lang else None
        except ClassNotFound:
            lexer = None
        if lexer is None:
            # 未标注语言：按内容猜；猜不到就用纯文本
            try:
                from pygments.lexers import guess_lexer
                lexer = guess_lexer(code) if code.strip() else None
            except Exception:
                lexer = None
        formatter = HtmlFormatter(
            style=highlight_style,
            cssclass='codehilite',
            linenos='table' if show_linenos else False,
            nowrap=False,
        )
        if lexer is None:
            from pygments.lexers.special import TextLexer
            lexer = TextLexer()
        try:
            rendered = highlight(code, lexer, formatter)
        except Exception as e:  # pragma: no cover - 极端输入
            log.warning('代码高亮失败，降级为纯文本: %s', e)
            rendered = ('<div class="codehilite"><pre><code>' + html.escape(code) + '</code></pre></div>')
        classes = 'code-block' + (' code-wrap' if wrap_code else ' code-nowrap')
        return f'<div class="{classes}">{rendered}</div>'

    md.add_render_rule('fence', _fence)
    return md


def _slugify(text: str) -> str:
    slug = re.sub(r'[^\w\u4e00-\u9fff-]+', '-', text.strip().lower())
    return slug.strip('-') or 'section'


_FRONT_MATTER_RE = re.compile(r'\A---[ \t]*\r?\n.*?\r?\n---[ \t]*(?:\r?\n|\Z)', re.S)


def strip_front_matter(source: str) -> str:
    """去掉 YAML front matter，避免它被当成正文输出。"""
    m = _FRONT_MATTER_RE.match(source)
    return source[m.end():] if m else source


def _wrap_tables(html_body: str) -> str:
    """给每个 <table> 套 .table-wrap，用于宽表自适应。"""
    return re.sub(r'(<table>)', r'<div class="table-wrap">\1', html_body).replace(
        '</table>', '</table></div>')


def _populate_math(html_body: str, items: List[dict]) -> str:
    def repl(m: re.Match) -> str:
        idx = int(m.group(1))
        if idx >= len(items):
            return m.group(0)
        return _render_math('', idx, items)

    # 独立公式被包在 <p> 里时，替换成块级 div 并去掉空段落
    html_body = re.sub(r'<p>\s*(@@MD2PDFMATH\d+@@)\s*</p>', lambda m: (
        _render_math('', int(MATH_TOKEN_RE.match(m.group(1)).group(1)), items)
        if items[int(MATH_TOKEN_RE.match(m.group(1)).group(1))]['display'] else
        '<p>' + _render_math('', int(MATH_TOKEN_RE.match(m.group(1)).group(1)), items) + '</p>'
    ), html_body)
    return MATH_TOKEN_RE.sub(repl, html_body)


def _inline_math_in_headings(tokens, items) -> None:
    """只处理标题内的公式占位：换成 $tex$，避免目录出现 @@MD2PDFMATHn@@。"""
    for i, token in enumerate(tokens):
        if token.type != 'inline' or not token.children:
            continue
        prev = tokens[i - 1] if i > 0 else None
        if prev is None or prev.type != 'heading_open':
            continue
        for child in token.children:
            if child.type != 'text' or '@@MD2PDFMATH' not in child.content:
                continue
            child.content = re.sub(
                r'@@MD2PDFMATH(\d+)@@',
                lambda m: ('$' + items[int(m.group(1))]['tex'] + '$')
                if int(m.group(1)) < len(items) else m.group(0),
                child.content,
            )


def render_markdown(md_source: str, style: dict) -> Tuple[str, List[dict], dict]:
    """Markdown 文本 → (HTML 片段, 标题列表, 统计信息)。"""
    extractor = MathExtractor()
    protected = extractor.extract(strip_front_matter(md_source or ''))
    md = make_md(style)
    tokens = md.parse(protected)
    _inline_math_in_headings(tokens, extractor.items)
    html_body = md.renderer.render(tokens, md.options, {})
    headings = _extract_headings(tokens, int(style.get('toc_depth', 3) or 3))
    html_body = _wrap_tables(html_body)
    html_body = _populate_math(html_body, extractor.items)
    stats = {
        'math_count': len(extractor.items),
        'heading_count': len(headings),
        'code_blocks': html_body.count('code-block'),
    }
    return html_body, headings, stats


def build_toc(headings: List[dict], style: dict, page_map: Dict[str, int] = None) -> str:
    """生成目录 HTML。page_map: heading id/text → 页码（可缺省）。"""
    if not headings:
        return ''
    page_map = page_map or {}
    rows = []
    for h in headings:
        label = html.escape(h['text'])
        page = page_map.get(h['id']) or page_map.get(h['text']) or ''
        cls = f'toc-l{h["level"]}'
        page_html = f'<span class="toc-page">{page}</span>' if page != '' else '<span class="toc-page"></span>'
        rows.append(f'<li class="{cls}"><span class="toc-text">{label}</span>{page_html}</li>')
    title = '目录' if (style.get('lang') or 'zh') == 'zh' else 'Contents'
    return ('<nav class="toc"><div class="toc-title">' + title + '</div><ul>'
            + ''.join(rows) + '</ul></nav>')

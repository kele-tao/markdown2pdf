"""版式层：把样式字典编译成打印 CSS 与 Chromium 页眉页脚模板。"""
import html as html_lib
import re
from typing import Tuple

from .code_themes import block_background, build_css as build_highlight_css

_SAFE_COLOR_RE = re.compile(r'^(#[0-9a-fA-F]{3,8}|rgba?\([\d\s.,%]+\)|[a-zA-Z]+)$')


def _color(value: str, default: str) -> str:
    value = (value or '').strip()
    return value if _SAFE_COLOR_RE.match(value) else default


def _safe_css_text(value: str) -> str:
    """CSS 字符串注入防护。"""
    text = str(value or '')
    text = text.replace('</style', '<\\/style').replace('{{', '').replace('}}', '')
    text = text.replace('"', '\\"').replace('\n', ' ')
    return text[:200]


def _float(value, default: float, low: float, high: float) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, num))


def build_css(style: dict, *, for_weasyprint: bool = False) -> str:
    """生成完整打印样式表。"""
    accent = _color(style.get('accent_color'), '#1d4ed8')
    text_color = _color(style.get('text_color'), '#1f2328')
    heading_color = _color(style.get('heading_color'), '#11161c')
    link_color = _color(style.get('link_color'), accent)
    margin = style.get('page_margin') or '2.54cm'
    font_size = style.get('font_size') or '12pt'
    line_height = style.get('line_height') or '1.75'
    font_family = style.get('font_family') or 'sans-serif'
    text_align = style.get('text_align') or 'justify'
    header_size = style.get('header_footer_font_size') or '9pt'
    code_theme = style.get('code_theme', 'github')
    prefer_dark = bool(style.get('code_dark'))
    code_bg = block_background(code_theme, prefer_dark)
    highlight_css = build_highlight_css(code_theme or 'github', prefer_dark)

    h1_break = 'break-before: page;' if style.get('h1_page_break') else ''
    orphan = 'break-after: avoid; break-inside: avoid;' if style.get('avoid_heading_orphan', True) else ''
    block_guard = 'break-inside: avoid;' if style.get('avoid_block_split', True) else ''
    img_max_w = style.get('image_max_width') or '100%'
    img_max_h = style.get('image_max_height') or ''
    img_max_h_css = f'max-height: {img_max_h};' if img_max_h else ''
    code_wrap = 'pre-wrap' if style.get('code_wrap', True) else 'pre'
    theme_css = (style.get('theme_css') or '').replace('var(--accent)', accent)

    watermark_css = ''
    wm_text = (style.get('watermark_text') or '').strip()
    if wm_text:
        opacity = _float(style.get('watermark_opacity'), 0.08, 0.01, 1.0)
        angle = _float(style.get('watermark_angle'), -30, -90, 90)
        size = style.get('watermark_size') or '48pt'
        watermark_css = f"""
.watermark {{
    position: fixed; inset: 0; display: flex; align-items: center; justify-content: center;
    transform: rotate({angle}deg); font-size: {size};
    color: rgba(0, 0, 0, {opacity}); font-weight: 700; letter-spacing: .12em;
    pointer-events: none; z-index: 9999; text-align: center; white-space: pre-wrap;
}}
"""

    weasy_page_boxes = ''
    if for_weasyprint:
        header_text = _safe_css_text(style.get('header_text'))
        footer_text = _safe_css_text(style.get('footer_text'))
        pn_format = _safe_css_text(style.get('page_number_format') or '{page} / {total}')
        pn_css = pn_format.replace('{page}', 'counter(page)').replace('{total}', 'counter(pages)')
        top = f'@top-center {{ content: "{header_text}"; font-size: {header_size}; color: #6b7280; }}' if header_text else ''
        bottom = ''
        if style.get('show_page_number', True):
            bottom = f'@bottom-center {{ content: "{pn_css}"; font-size: {header_size}; color: #6b7280; }}'
        elif footer_text:
            bottom = f'@bottom-center {{ content: "{footer_text}"; font-size: {header_size}; color: #6b7280; }}'
        weasy_page_boxes = top + bottom

    return f"""
@page {{
    size: A4;
    margin: {margin};
    {weasy_page_boxes}
}}
:root {{ --accent: {accent}; --text: {text_color}; --heading: {heading_color}; }}
html {{ font-size: {font_size}; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
body {{
    font-family: {font_family};
    color: {text_color};
    line-height: {line_height};
    text-align: {text_align};
    margin: 0; padding: 0;
    word-break: normal; overflow-wrap: break-word;
    font-variant-ligatures: normal;
}}
p {{ margin: 0 0 .85em; orphans: 3; widows: 3; }}
a {{ color: {link_color}; text-decoration: none; }}
h1, h2, h3, h4, h5, h6 {{
    color: {heading_color}; font-weight: 700; line-height: 1.32;
    margin: 1.6em 0 .7em; text-align: left; break-after: avoid; break-inside: avoid;
}}
h1 {{ font-size: 2em; {h1_break} }}
h1:first-of-type {{ break-before: avoid; }}
h2 {{ font-size: 1.5em; }}
h3 {{ font-size: 1.22em; }}
h4 {{ font-size: 1.08em; }}
h5, h6 {{ font-size: 1em; }}
ul, ol {{ padding-left: 1.8em; margin: 0 0 .9em; }}
li > p {{ margin-bottom: .3em; }}
li {{ break-inside: avoid; }}
hr {{ border: none; border-top: 1px solid #d8dee5; margin: 2em 0; }}
blockquote {{
    margin: 1.1em 0; padding: .6em 1.1em; color: #44505f;
    background: #f7f9fb; border-left: 3px solid {accent}; {block_guard}
}}
blockquote > :last-child {{ margin-bottom: 0; }}
img {{ max-width: {img_max_w}; {img_max_h_css} height: auto; display: block;
       margin: 1.1em auto; {block_guard} }}
figure {{ margin: 1.2em 0; }}
figcaption {{ font-size: .86em; color: #6b7280; text-align: center; }}
/* ---------- 表格：宽表自适应 + 跨页表头 ---------- */
.table-wrap {{ width: 100%; margin: 1.2em 0; overflow: hidden; }}
table {{
    width: 100%; border-collapse: collapse; table-layout: fixed;
    font-size: .93em; break-inside: auto;
}}
thead {{ display: table-header-group; }}
tfoot {{ display: table-footer-group; }}
tr {{ break-inside: avoid; }}
th, td {{
    border: 1px solid #d5dbe2; padding: .5em .65em; text-align: left;
    vertical-align: top; word-break: break-word; overflow-wrap: anywhere;
}}
th {{ background: #eef2f7; font-weight: 700; color: {heading_color}; }}
tbody tr:nth-child(even) td {{ background: #fafbfc; }}
/* ---------- 代码 ---------- */
.code-block {{ {block_guard} margin: 1.1em 0; border: 1px solid #d8dee5; border-radius: 6px; overflow: hidden; }}
.code-block .codehilite {{ background: {code_bg}; margin: 0; }}
.code-block pre {{
    margin: 0; padding: .85em 1em; background: transparent;
    font-family: "Cascadia Mono", "SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace;
    font-size: .84em; line-height: 1.55; white-space: {code_wrap}; word-break: break-word;
    tab-size: 4;
}}
.code-block .codehilite td.linenos {{ user-select: none; }}
.code-block .codehilite table {{ width: 100%; border: none; table-layout: auto; }}
.code-block .codehilite td, .code-block .codehilite th {{ border: none; padding: 0; }}
.code-block .codehilite td.linenos pre {{ color: #9aa4b2; padding-right: .6em; text-align: right; }}
code, tt {{
    font-family: "Cascadia Mono", "SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace;
    font-size: .88em; background: #f1f4f8; padding: .1em .32em; border-radius: 3px;
}}
.code-block code, .code-block pre code {{ background: transparent; padding: 0; font-size: 1em; }}
/* ---------- 公式：不跨页截断 ---------- */
.katex, .katex-display, .math, .math-display {{ break-inside: avoid; }}
.math-display {{ break-inside: avoid; margin: 1em 0; text-align: center; }}
.katex-display > .katex {{ white-space: normal; }}
/* 正文起点标记：仅用于文本定位，不参与视觉 */
.body-start-marker {{ font-size: 1pt; color: transparent; opacity: 0.01; line-height: 0; }}
/* ---------- 目录 ---------- */
.toc {{ break-after: page; margin: 0 0 1.5em; }}
.toc-title {{ font-size: 1.5em; font-weight: 700; margin-bottom: .8em; color: {heading_color}; }}
.toc ul {{ list-style: none; padding: 0; margin: 0; }}
.toc li {{ display: flex; align-items: baseline; gap: .5em; margin: .28em 0; break-inside: avoid; }}
.toc-text {{ flex: 1; border-bottom: 1px dotted #c9d1d9; }}
.toc-page {{ font-variant-numeric: tabular-nums; color: #6b7280; }}
.toc-l2 {{ padding-left: 1.4em; font-size: .95em; }}
.toc-l3 {{ padding-left: 2.8em; font-size: .9em; color: #4b5563; }}
.toc-l4, .toc-l5, .toc-l6 {{ padding-left: 4.2em; font-size: .88em; color: #6b7280; }}
/* ---------- 脚注 ---------- */
.footnote-ref {{ font-size: .8em; vertical-align: super; }}
.footnote-backref {{ text-decoration: none; }}
section.footnotes {{ margin-top: 2em; font-size: .88em; color: #4b5563; }}
section.footnotes hr {{ margin: 1em 0; }}
/* ---------- 打印补充 ---------- */
p, li, td, th, blockquote {{ orphans: 3; widows: 3; }}
{watermark_css}
{highlight_css}
{theme_css}
"""


def build_header_footer(style: dict) -> Tuple[str, str]:
    """Chromium 页眉/页脚模板（CJK 字体必须显式声明）。"""
    font = style.get('font_family') or '"Microsoft YaHei", sans-serif'
    font = font.replace('"', "'")
    size = style.get('header_footer_font_size') or '9pt'
    header_text = html_lib.escape((style.get('header_text') or '').strip())[:160]
    footer_text = html_lib.escape((style.get('footer_text') or '').strip())[:160]
    align = style.get('header_align', 'center')
    if align not in ('left', 'center', 'right'):
        align = 'center'
    show_pn = style.get('show_page_number', True)

    base = (f"font-family:{font};font-size:{size};color:#6b7280;width:100%;"
            f"padding:0 12mm;box-sizing:border-box;")
    header = ''
    if header_text:
        header = (f'<div style="{base}text-align:{align};border-bottom:0.5px solid #e2e8f0;'
                  f'padding-bottom:3px;"><span>{header_text}</span></div>')
    else:
        header = f'<div style="{base}"></div>'

    parts = []
    if footer_text:
        parts.append(f'<span>{footer_text}</span>')
    if show_pn:
        fmt = style.get('page_number_format') or '{page} / {total}'
        fmt = html_lib.escape(fmt)[:80]
        pn = (fmt.replace('{page}', '<span class="pageNumber"></span>')
                 .replace('{total}', '<span class="totalPages"></span>'))
        parts.append(f'<span>{pn}</span>')
    if not parts:
        footer = f'<div style="{base}"></div>'
    else:
        sep = ' &nbsp;·&nbsp; ' if len(parts) > 1 else ''
        footer = (f'<div style="{base}text-align:center;border-top:0.5px solid #e2e8f0;'
                  f'padding-top:3px;">' + sep.join(parts) + '</div>')
    return header, footer

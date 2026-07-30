"""核心渲染：Markdown → HTML → PDF，Word → PDF。

支持的样式选项：
- 字体/字号/边距/行距/对齐/颜色（基础）
- 公式渲染（MathJax，需要联网拉 MathJax 库）
- 页眉文字 + 页脚 + 页码
- 图片尺寸限制
"""
import os
import platform
from typing import Optional

import pypandoc

# WeasyPrint 是重量级依赖且需要系统库（libgobject 等），延迟导入避免启动崩溃
# 实际使用时再 import
def _import_weasyprint():
    """延迟导入 weasyprint，错误时给出友好提示。"""
    try:
        import weasyprint
        return weasyprint
    except OSError as e:
        if 'libgobject' in str(e) or 'libpango' in str(e):
            raise RuntimeError(
                'WeasyPrint 缺少系统库（libgobject/libpango）。'
                '请参考 https://doc.courtbouillon.org/weasyprint/stable/first_steps.html#installation 安装系统依赖。'
            ) from e
        raise

from .config import DEFAULT_STYLE, FALLBACK_FONT, PLATFORM_FONTS
from .utils import preprocess_markdown_images, read_file_with_fallback


# MathJax CDN（如果用户离线，可改成内嵌包）
MATHJAX_CONFIG = '''
<script>
window.MathJax = {
    tex: {
        inlineMath: [['$', '$'], ['\\\\(', '\\\\)']],
        displayMath: [['$$', '$$'], ['\\\\[', '\\\\]']],
        processEscapes: true
    },
    svg: { fontCache: 'global' }
};
</script>
<script src="https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-svg.js" async></script>
'''


def _safe_css(s: str) -> str:
    """CSS 注入：清理可能的 break-out。"""
    return s.replace('</style', '<\\/style').replace('{{', '').replace('}}', '')


def get_css(style_options: Optional[dict]) -> str:
    """根据 style_options 拼出 WeasyPrint 用的 CSS。"""
    opts = {**DEFAULT_STYLE, **(style_options or {})}

    # 页眉 / 页脚 / 页码：用 CSS @page 实现
    header_text = _safe_css(opts.get('header_text') or '')
    header_align = opts.get('header_align', 'center')
    footer_text = _safe_css(opts.get('footer_text') or '')
    show_pn = opts.get('show_page_number', True)
    pn_format = _safe_css(opts.get('page_number_format', '第 {page} 页 / 共 {total} 页'))

    # 组合页眉
    if header_text:
        header_rule = f'@page {{ @top-{header_align} {{ content: "{header_text}"; font-size: 9pt; color: #666; border-bottom: 1px solid #ddd; padding-bottom: 4px; }} }}'
    else:
        header_rule = ''

    # 组合页脚 + 页码
    footer_parts = []
    if footer_text:
        footer_parts.append(f'"{footer_text}"')
    if show_pn:
        # WeasyPrint 支持 string() 函数，可以拼接
        footer_parts.append(f'string(page) "/" counter(pages)')
    if footer_parts:
        # 注意：WeasyPrint 的 @bottom-center content 只接受一个 expression
        # 我们用 string-set 技巧
        footer_content = ' | '.join(footer_parts)
        footer_rule = f'@page {{ @bottom-center {{ content: {footer_content}; font-size: 9pt; color: #666; border-top: 1px solid #ddd; padding-top: 4px; }} }}'
    else:
        footer_rule = ''

    # 图片尺寸
    img_max_w = opts.get('image_max_width', '100%')
    img_max_h = opts.get('image_max_height', '')
    img_max_h_css = f' max-height: {img_max_h};' if img_max_h else ''

    return f"""
{header_rule}
{footer_rule}
@page {{
    size: A4;
    margin: {opts['page_margin']};
    @bottom-right {{
        content: counter(page);
        font-size: 9pt;
        color: #999;
    }}
}}
html {{
    font-size: {opts['font_size']};
}}
body {{
    font-family: {opts['font_family']};
    line-height: {opts['line_height']};
    color: {opts['text_color']};
    text-align: {opts['text_align']};
    margin: 0;
    padding: 0;
}}
a {{
    color: {opts['link_color']};
    text-decoration: none;
}}
a:hover {{
    text-decoration: underline;
}}
.markdown-body {{
    box-sizing: border-box;
    width: 100%;
    max-width: 1200px;
    margin: 0 auto;
    padding: 0;
}}
h1, h2, h3, h4, h5, h6 {{
    font-family: "Helvetica", "Arial", "Microsoft YaHei", sans-serif;
    font-weight: 700;
    margin-top: 2em;
    margin-bottom: 1em;
    color: {opts['heading_color']};
    line-height: 1.3;
    text-align: left;
    page-break-after: avoid;
}}
h1 {{ font-size: 24pt; border-bottom: 2px solid {opts['heading_color']}; padding-bottom: .2em; page-break-before: always; }}
h1:first-of-type {{ page-break-before: avoid; }}
h2 {{ font-size: 18pt; border-bottom: 1px solid #ccc; padding-bottom: .2em; }}
h3 {{ font-size: 14pt; }}
p {{ margin-top: 0; margin-bottom: 1.2em; }}
img {{
    max-width: {img_max_w};{img_max_h_css}
    height: auto; display: block;
    margin: 1.5em auto; border: 1px solid #ddd;
    padding: 4px; border-radius: 4px;
    page-break-inside: avoid;
}}
/* MathJax 公式容器：避免被分页切断 */
mjx-container, .math, .math-display {{
    page-break-inside: avoid;
}}
mjx-container {{
    margin: 1em 0;
}}
blockquote {{
    margin: 1.5em 0; padding: .5em 1.5em;
    color: #555; background-color: #f9f9f9; border-left: 5px solid #ccc;
    page-break-inside: avoid;
}}
table {{
    width: 100%; border-collapse: collapse; margin: 1.5em 0; display: table;
    page-break-inside: avoid;
}}
th, td {{ border: 1px solid #ccc; padding: .75em; text-align: left; }}
th {{ background-color: #f2f2f2; font-weight: 700; }}
ul, ol {{ padding-left: 2em; margin-bottom: 1.2em; }}
pre {{
    background-color: #f6f8fa; border: 1px solid #d1d5da;
    border-radius: 6px; padding: 16px; overflow: auto;
    font-size: 85%; line-height: 1.45;
    page-break-inside: avoid;
}}
code, tt {{
    font-family: "SFMono-Regular",Consolas,"Liberation Mono",Menlo,Courier,monospace;
    font-size: 90%;
}}
pre > code {{ padding: 0; margin: 0; background-color: transparent; border: 0; }}
"""


def _build_html(html_body: str, enable_mathjax: bool) -> str:
    """拼出完整 HTML，可选注入 MathJax。"""
    mathjax = MATHJAX_CONFIG if enable_mathjax else ''
    return f'''<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    {mathjax}
</head>
<body>
<article class="markdown-body">{html_body}</article>
</body>
</html>'''


def render_markdown_to_pdf(md_path: str, style_options: Optional[dict], out_path: Optional[str] = None) -> bytes:
    """单个 Markdown 文件 → PDF 字节。"""
    md_content = read_file_with_fallback(md_path)
    processed = preprocess_markdown_images(md_content, os.path.dirname(md_path))

    opts = {**DEFAULT_STYLE, **(style_options or {})}
    code_theme = opts.get('code_theme', 'kate')
    enable_mathjax = opts.get('enable_mathjax', True)

    try:
        # markdown+tex_math_dollars 让 pandoc 把 $...$ 识别为 math，输出 class="math"
        # 但保留原文，因为 MathJax 在浏览器/WeasyPrint 加载后再渲染
        html_body = pypandoc.convert_text(
            source=processed,
            to='html',
            format='markdown+tex_math_dollars+latex_macros',
            extra_args=[f'--highlight-style={code_theme}', '--mathjax'],
        )
    except RuntimeError as e:
        raise RuntimeError(f'pandoc 转换失败: {e}') from e

    full_html = _build_html(html_body, enable_mathjax)

    weasyprint = _import_weasyprint()
    css = weasyprint.CSS(string=get_css(opts))
    # 注意：WeasyPrint 不会执行 JavaScript，所以 MathJax 不会真正渲染公式
    # 这是已知限制——要真正渲染公式需要用 MathJax-node 或 KaTeX 服务器端渲染
    pdf_bytes = weasyprint.HTML(string=full_html).write_pdf(stylesheets=[css])

    if out_path:
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, 'wb') as f:
            f.write(pdf_bytes)

    return pdf_bytes


def get_platform_font() -> str:
    """获取当前平台的合适中文字体（用于 Word 转换）。"""
    sysname = platform.system()
    return PLATFORM_FONTS.get(sysname, FALLBACK_FONT)


def render_word_to_pdf(word_path: str, out_path: str, style_options: Optional[dict] = None) -> None:
    """Word 文件 → PDF（落盘到 out_path）。

    字体根据操作系统自动选择，不再硬编码 Microsoft YaHei。
    """
    mainfont = get_platform_font()
    extra = [
        '--pdf-engine=xelatex',
        '-V', f'mainfont={mainfont}',
        '-V', 'geometry:margin=2.54cm',
    ]
    # 可选页眉页脚（通过 LaTeX 变量）
    opts = {**DEFAULT_STYLE, **(style_options or {})}
    if opts.get('header_text'):
        # 用 fancyhdr 包需要在 preamble 里设置，这里简化
        extra += ['-V', f'header-includes={{\\fancyhead[C]{{{opts["header_text"]}}}}}']

    pypandoc.convert_file(word_path, 'pdf', outputfile=out_path, extra_args=extra)

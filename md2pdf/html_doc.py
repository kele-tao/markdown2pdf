"""组装可打印 HTML 文档（含离线 KaTeX、页眉页脚注入点、水印、目录）。"""
import html as html_lib
import os
from typing import List, Optional

from .config import VENDOR_DIR
from .layout import build_css

KATEX_DIR = os.path.join(VENDOR_DIR, 'katex')


def _file_url(path: str) -> str:
    return 'file:///' + os.path.abspath(path).replace(os.sep, '/')


def katex_assets_html() -> str:
    """离线 KaTeX 资源（CSS + JS），缺文件时静默降级。"""
    css = os.path.join(KATEX_DIR, 'katex.min.css')
    js = os.path.join(KATEX_DIR, 'katex.min.js')
    if not (os.path.isfile(css) and os.path.isfile(js)):
        return ''
    return (f'<link rel="stylesheet" href="{_file_url(css)}">'
            f'<script src="{_file_url(js)}"></script>')


def math_bootstrap_js() -> str:
    """在浏览器端把 data-tex 渲染成矢量字形；失败时保留 TeX 原文不报错。"""
    return """
(function () {
  window.__md2pdfReady = false;
  window.__md2pdfMathErrors = 0;
  function done() { window.__md2pdfReady = true; }
  if (typeof katex === 'undefined') { done(); return; }
  try {
    var nodes = document.querySelectorAll('[data-tex]');
    for (var i = 0; i < nodes.length; i++) {
      var el = nodes[i];
      var tex = el.getAttribute('data-tex') || '';
      var display = el.getAttribute('data-display') === '1';
      try {
        katex.render(tex, el, {displayMode: display, throwOnError: false, strict: false,
                               trust: false, output: 'html'});
      } catch (e) { window.__md2pdfMathErrors++; }
    }
  } catch (e) { window.__md2pdfMathErrors++; }
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(done); setTimeout(done, 3000);
  } else { done(); }
})();
"""


def build_document(body_html: str, style: dict, *, toc_html: str = '',
                   title: str = '', for_weasyprint: bool = False) -> str:
    """返回完整 HTML 文档字符串。"""
    css = build_css(style, for_weasyprint=for_weasyprint)
    watermark = ''
    wm_text = (style.get('watermark_text') or '').strip()
    if wm_text:
        watermark = f'<div class="watermark">{html_lib.escape(wm_text)}</div>'

    assets = '' if for_weasyprint else katex_assets_html()
    bootstrap = '' if for_weasyprint else f'<script>{math_bootstrap_js()}</script>'
    safe_title = html_lib.escape(title or 'document')

    return f"""<!DOCTYPE html>
<html lang="{html_lib.escape(style.get('lang') or 'zh')}">
<head>
<meta charset="utf-8">
<title>{safe_title}</title>
{assets}
<style>
{css}
</style>
</head>
<body>
{watermark}
{toc_html}
<article class="markdown-body">
{body_html}
</article>
{bootstrap}
</body>
</html>"""


def page_map_css(pages: List[int]) -> str:
    """预留：逐页微调（当前未使用）。"""
    return ''

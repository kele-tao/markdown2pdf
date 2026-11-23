"""渲染引擎探测与 HTML → PDF 打印。

主引擎：Playwright + Chromium（无头浏览器打印，完整 CSS / KaTeX / 字体）。
降级引擎：WeasyPrint（不执行 JavaScript，公式退化为 TeX 原文）。

Chromium 以一个常驻工作线程持有：避免了每次转换都启动浏览器，
同时把「同步 API 不能跨线程/重入」的问题收敛在一个线程里。
"""
import logging
import os
import queue
import shutil
import subprocess
import threading
import time
from typing import Optional

from .config import (
    ALLOW_ENGINE_FALLBACK, RENDER_ENGINE, SOFFICE_CANDIDATES, VENDOR_DIR,
)

log = logging.getLogger(__name__)

KATEX_DIR = os.path.join(VENDOR_DIR, 'katex')


class EngineUnavailable(RuntimeError):
    """渲染引擎缺失（给上层转成 engine_unavailable 错误码）。"""


# ======================================================================
# 依赖探测
# ======================================================================

_probe_cache: dict = {}
_probe_lock = threading.Lock()


def _playwright_available() -> bool:
    try:
        import playwright  # noqa: F401
        from playwright.sync_api import sync_playwright  # noqa: F401
        return True
    except Exception:
        return False


def _chromium_available() -> bool:
    """真正启动一次 Chromium 判断可用性（结果缓存）。"""
    if 'chromium' in _probe_cache:
        return _probe_cache['chromium']
    with _probe_lock:
        if 'chromium' in _probe_cache:
            return _probe_cache['chromium']
        ok = False
        if _playwright_available():
            try:
                from playwright.sync_api import sync_playwright
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(args=['--no-sandbox'])
                    ok = browser.is_connected()
                    browser.close()
            except Exception as e:
                log.warning('Chromium 不可用: %s', e)
        _probe_cache['chromium'] = ok
        return ok


def _weasyprint_available() -> bool:
    if 'weasy' in _probe_cache:
        return _probe_cache['weasy']
    try:
        import weasyprint  # noqa: F401
        ok = True
    except Exception as e:
        log.warning('WeasyPrint 不可用: %s', e)
        ok = False
    _probe_cache['weasy'] = ok
    return ok


def find_soffice() -> Optional[str]:
    """定位 LibreOffice 可执行文件。"""
    if 'soffice' in _probe_cache:
        return _probe_cache['soffice']
    found = None
    for candidate in SOFFICE_CANDIDATES:
        if not candidate:
            continue
        if os.path.isfile(candidate):
            found = candidate
            break
        path = shutil.which(candidate)
        if path:
            found = path
            break
    _probe_cache['soffice'] = found
    return found


def find_pandoc() -> Optional[str]:
    if 'pandoc' in _probe_cache:
        return _probe_cache['pandoc']
    path = shutil.which('pandoc')
    _probe_cache['pandoc'] = path
    return path


def engine_status(force: bool = False) -> dict:
    """引擎状态（供 /api/engines 与前端展示）。"""
    if force:
        _probe_cache.clear()
    chromium = _chromium_available()
    weasy = _weasyprint_available()
    soffice = find_soffice()
    pandoc = find_pandoc()
    active = pick_engine()
    return {
        'markdown_engine': active,
        'chromium': {
            'available': chromium,
            'label': 'Chromium 无头浏览器',
            'hint': '' if chromium else '安装方式：python -m playwright install chromium',
        },
        'weasyprint': {
            'available': weasy,
            'label': 'WeasyPrint（降级引擎，不执行 JavaScript）',
            'hint': '' if weasy else '安装方式：pip install weasyprint',
        },
        'libreoffice': {
            'available': bool(soffice),
            'path': soffice or '',
            'label': 'LibreOffice（Word 转换）',
            'hint': '' if soffice else '安装 LibreOffice 后重启服务；Windows 默认路径 C:\\Program Files\\LibreOffice',
        },
        'pandoc': {
            'available': bool(pandoc),
            'path': pandoc or '',
            'label': 'pandoc（Markdown 解析辅助）',
        },
    }


def pick_engine() -> str:
    """按配置与可用性决定使用的 Markdown 渲染引擎。"""
    configured = (RENDER_ENGINE or 'auto').lower()
    chromium = _chromium_available()
    weasy = _weasyprint_available()
    if configured == 'chromium':
        return 'chromium' if chromium else ('weasyprint' if weasy and ALLOW_ENGINE_FALLBACK else 'none')
    if configured == 'weasyprint':
        return 'weasyprint' if weasy else 'none'
    if chromium:
        return 'chromium'
    if weasy and ALLOW_ENGINE_FALLBACK:
        return 'weasyprint'
    return 'none'


# ======================================================================
# Chromium 常驻工作线程
# ======================================================================

class _PrintRequest:
    __slots__ = ('html', 'base_dir', 'out_path', 'style', 'timeout', 'done', 'error', 'pages')

    def __init__(self, html, base_dir, out_path, style, timeout):
        self.html = html
        self.base_dir = base_dir
        self.out_path = out_path
        self.style = style
        self.timeout = timeout
        self.done = threading.Event()
        self.error = None
        self.pages = 0


class ChromiumPrinter:
    """单线程持有 Playwright / Chromium，串行执行打印。"""

    def __init__(self) -> None:
        self._queue: 'queue.Queue' = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._started = False
        self._stopped = False

    # ---- 生命周期 ----
    def ensure_started(self) -> None:
        with self._lock:
            if self._started and self._thread and self._thread.is_alive():
                return
            self._started = True
            self._thread = threading.Thread(target=self._run, name='chromium-printer', daemon=True)
            self._thread.start()

    def shutdown(self) -> None:
        self._stopped = True
        self._queue.put(None)

    # ---- 对外接口 ----
    def print_pdf(self, html: str, base_dir: str, out_path: str, style: dict,
                  timeout: float = 120) -> int:
        self.ensure_started()
        req = _PrintRequest(html, base_dir, out_path, style, timeout)
        self._queue.put(req)
        if not req.done.wait(timeout + 5):
            raise EngineUnavailable(f'Chromium 打印超时（>{timeout}s）')
        if req.error:
            raise req.error
        return req.pages

    # ---- 工作线程 ----
    def _run(self) -> None:
        from playwright.sync_api import sync_playwright

        pw = None
        browser = None
        try:
            pw = sync_playwright().start()
            browser = pw.chromium.launch(args=[
                '--no-sandbox', '--disable-dev-shm-usage',
                '--font-render-hinting=none', '--disable-lcd-text',
            ])
            log.info('Chromium 打印引擎已就绪')
        except Exception as e:  # pragma: no cover - 环境问题
            log.error('Chromium 启动失败: %s', e)
            self._fail_all(e)
            return

        try:
            while not self._stopped:
                req = self._queue.get()
                if req is None:
                    break
                try:
                    req.pages = self._render(browser, req)
                except Exception as e:  # noqa: BLE001 - 单次失败不影响后续
                    req.error = e
                    log.warning('Chromium 打印失败: %s', e)
                finally:
                    req.done.set()
        finally:
            try:
                if browser:
                    browser.close()
            except Exception:
                pass
            try:
                if pw:
                    pw.stop()
            except Exception:
                pass
            log.info('Chromium 打印引擎已退出')

    def _fail_all(self, exc: Exception) -> None:
        while True:
            try:
                req = self._queue.get_nowait()
            except queue.Empty:
                return
            if req is not None:
                req.error = EngineUnavailable(str(exc))
                req.done.set()

    def _render(self, browser, req: _PrintRequest) -> int:
        from .layout import build_header_footer

        style = req.style or {}
        margin_cm = _margin_parts(style.get('page_margin') or '2.54cm',
                                  style.get('header_text'), style.get('footer_text'),
                                  style.get('show_page_number', True))
        header_html, footer_html = build_header_footer(style)

        html_path = os.path.join(req.base_dir, '_print.html')
        os.makedirs(req.base_dir, exist_ok=True)
        with open(html_path, 'w', encoding='utf-8') as f:
            f.write(req.html)

        context = browser.new_context(java_script_enabled=True)
        page = context.new_page()
        page.set_default_timeout(int(req.timeout * 1000))
        try:
            page.goto('file:///' + html_path.replace(os.sep, '/'), wait_until='load')
            # 等待 KaTeX 渲染完成（页面脚本会设置 __md2pdfReady）
            try:
                page.wait_for_function('window.__md2pdfReady === true', timeout=int(req.timeout * 1000))
            except Exception:
                log.warning('等待公式渲染超时，继续打印（可能有无公式文档）')
            try:
                page.evaluate('document.fonts && document.fonts.ready')
            except Exception:
                pass
            os.makedirs(os.path.dirname(req.out_path) or '.', exist_ok=True)
            page.pdf(
                path=req.out_path,
                format='A4',
                print_background=True,
                prefer_css_page_size=True,
                display_header_footer=True,
                header_template=header_html,
                footer_template=footer_html,
                margin=margin_cm,
            )
        finally:
            try:
                context.close()
            except Exception:
                pass
            try:
                if os.path.isfile(html_path):
                    os.remove(html_path)
            except OSError:
                pass
        return _count_pages(req.out_path)


def _margin_parts(margin: str, header_text: str, footer_text: str, show_pn: bool) -> dict:
    """把 "2.54cm" / "2cm 2.5cm" 解析成 Chromium 需要的四边 margin。

    Chromium 的页眉页脚绘制在页边距区域内，因此当启用页眉/页脚时，
    顶部/底部边距至少要 1.6cm，否则内容会被裁切。
    """
    raw = (margin or '2.54cm').strip()
    parts = raw.split()
    try:
        if len(parts) == 1:
            top = bottom = left = right = parts[0]
        elif len(parts) == 2:
            top = bottom = parts[0]
            left = right = parts[1]
        elif len(parts) == 4:
            top, right, bottom, left = parts
        else:
            top = bottom = left = right = '2.54cm'
    except ValueError:
        top = bottom = left = right = '2.54cm'

    has_header = bool(header_text)
    has_footer = bool(footer_text) or bool(show_pn)
    if has_header:
        top = _at_least(top, 1.7)
    if has_footer:
        bottom = _at_least(bottom, 1.5)
    return {'top': top, 'bottom': bottom, 'left': left, 'right': right}


def _to_cm(value: str) -> float:
    v = (value or '').strip().lower()
    try:
        if v.endswith('mm'):
            return float(v[:-2]) / 10.0
        if v.endswith('cm'):
            return float(v[:-2])
        if v.endswith('in'):
            return float(v[:-2]) * 2.54
        if v.endswith('pt'):
            return float(v[:-2]) * 2.54 / 72.0
        if v.endswith('px'):
            return float(v[:-2]) * 2.54 / 96.0
        return float(v)
    except ValueError:
        return 0.0


def _at_least(value: str, minimum_cm: float) -> str:
    if _to_cm(value) >= minimum_cm:
        return value
    return f'{minimum_cm}cm'


def _count_pages(pdf_path: str) -> int:
    try:
        from pypdf import PdfReader
        with open(pdf_path, 'rb') as f:
            return len(PdfReader(f).pages)
    except Exception:
        return 0


_printer_singleton: Optional[ChromiumPrinter] = None
_printer_lock = threading.Lock()


def get_printer() -> ChromiumPrinter:
    global _printer_singleton
    with _printer_lock:
        if _printer_singleton is None:
            _printer_singleton = ChromiumPrinter()
        return _printer_singleton


# ======================================================================
# 对外渲染入口
# ======================================================================

def render_with_weasyprint(html: str, base_dir: str, out_path: str, style: dict) -> int:
    """降级引擎：不执行 JavaScript。"""
    try:
        import weasyprint
    except Exception as e:
        raise EngineUnavailable('WeasyPrint 不可用') from e
    from .layout import build_css
    css = build_css(style, for_weasyprint=True)
    os.makedirs(os.path.dirname(out_path) or '.', exist_ok=True)
    doc = weasyprint.HTML(string=html, base_url=base_dir)
    doc.write_pdf(out_path, stylesheets=[weasyprint.CSS(string=css)])
    return _count_pages(out_path)


def render_html_to_pdf(html: str, base_dir: str, out_path: str, style: dict,
                       timeout: float = 120, engine: Optional[str] = None) -> dict:
    """HTML → PDF。返回 {engine, pages, degraded}。"""
    chosen = engine or pick_engine()
    if chosen == 'none':
        raise EngineUnavailable(
            '没有可用的 PDF 渲染引擎：请安装 Playwright Chromium 或 WeasyPrint')
    if chosen == 'chromium':
        try:
            pages = get_printer().print_pdf(html, base_dir, out_path, style, timeout=timeout)
            return {'engine': 'chromium', 'pages': pages, 'degraded': False}
        except Exception as e:
            if not ALLOW_ENGINE_FALLBACK or not _weasyprint_available():
                raise
            log.warning('Chromium 渲染失败，降级 WeasyPrint: %s', e)
            pages = render_with_weasyprint(html, base_dir, out_path, style)
            return {'engine': 'weasyprint', 'pages': pages, 'degraded': True}
    pages = render_with_weasyprint(html, base_dir, out_path, style)
    return {'engine': 'weasyprint', 'pages': pages, 'degraded': True}


# ======================================================================
# LibreOffice 自检
# ======================================================================

def soffice_is_usable() -> dict:
    """轻量检查 soffice 能否启动（不转换文件）。"""
    path = find_soffice()
    if not path:
        return {'available': False, 'path': '', 'version': '', 'error': 'soffice 未找到'}
    try:
        out = subprocess.run([path, '--version'], capture_output=True, text=True, timeout=20)
        version = (out.stdout or out.stderr or '').strip().splitlines()
        return {
            'available': out.returncode == 0,
            'path': path,
            'version': version[0] if version else '',
            'error': '' if out.returncode == 0 else (out.stderr or '')[:200],
        }
    except Exception as e:
        return {'available': False, 'path': path, 'version': '', 'error': str(e)[:200]}

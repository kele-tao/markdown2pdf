"""代码高亮主题：浅色 / 深色各不少于 4 套，统一由 Pygments 生成 CSS（完全离线）。"""
import logging
from typing import Dict, List

from pygments.formatters import HtmlFormatter
from pygments.styles import get_style_by_name

log = logging.getLogger(__name__)

# id → (Pygments 样式名, 显示名, 明暗)
# 每组至少 4 套，保证「深浅各 ≥4」可被测试断言。
CODE_THEMES: Dict[str, dict] = {
    # ---- 浅色 ----
    'github':        {'pygments': 'default',        'label': 'GitHub',        'mode': 'light'},
    'tango':         {'pygments': 'tango',          'label': 'Tango',         'mode': 'light'},
    'friendly':      {'pygments': 'friendly',       'label': 'Friendly',      'mode': 'light'},
    'xcode':         {'pygments': 'xcode',          'label': 'Xcode',         'mode': 'light'},
    'solarized-light': {'pygments': 'solarized-light', 'label': 'Solarized Light', 'mode': 'light'},
    'perldoc':       {'pygments': 'perldoc',        'label': 'Perldoc',       'mode': 'light'},
    # ---- 深色 ----
    'monokai':       {'pygments': 'monokai',        'label': 'Monokai',       'mode': 'dark'},
    'dracula':       {'pygments': 'dracula',        'label': 'Dracula',       'mode': 'dark'},
    'github-dark':   {'pygments': 'github-dark',    'label': 'GitHub Dark',   'mode': 'dark'},
    'nord':          {'pygments': 'nord',           'label': 'Nord',          'mode': 'dark'},
    'one-dark':      {'pygments': 'one-dark',       'label': 'One Dark',      'mode': 'dark'},
    'gruvbox-dark':  {'pygments': 'gruvbox-dark',   'label': 'Gruvbox Dark',  'mode': 'dark'},
}

# 渲染引擎在「自动」模式下按文档主题选择
AUTO_LIGHT = 'github'
AUTO_DARK = 'github-dark'


def list_code_themes() -> List[dict]:
    return [
        {'id': tid, 'label': meta['label'], 'mode': meta['mode']}
        for tid, meta in CODE_THEMES.items()
    ]


def light_themes() -> List[str]:
    return [t for t, m in CODE_THEMES.items() if m['mode'] == 'light']


def dark_themes() -> List[str]:
    return [t for t, m in CODE_THEMES.items() if m['mode'] == 'dark']


def resolve(theme_id: str, prefer_dark: bool = False) -> str:
    """把用户选择解析成实际可用的主题 id。"""
    tid = (theme_id or '').strip().lower()
    if tid in ('auto', '', 'default'):
        return AUTO_DARK if prefer_dark else AUTO_LIGHT
    if tid not in CODE_THEMES:
        return AUTO_DARK if prefer_dark else AUTO_LIGHT
    return tid


def pygments_style(theme_id: str, prefer_dark: bool = False) -> str:
    tid = resolve(theme_id, prefer_dark)
    return CODE_THEMES[tid]['pygments']


def build_css(theme_id: str, prefer_dark: bool = False, scope: str = '.codehilite') -> str:
    """生成高亮 CSS。Pygments 缺样式时优雅回退到默认。"""
    style_name = pygments_style(theme_id, prefer_dark)
    try:
        style = get_style_by_name(style_name)
    except Exception as e:  # pragma: no cover - pygments 版本差异
        log.warning('代码主题 %s 不可用，回退 default: %s', style_name, e)
        style = get_style_by_name('default')
    try:
        formatter = HtmlFormatter(style=style)
        return formatter.get_style_defs(scope)
    except Exception as e:  # pragma: no cover
        log.warning('生成代码高亮 CSS 失败: %s', e)
        return ''


def block_background(theme_id: str, prefer_dark: bool = False) -> str:
    """代码块底色（Pygments 的 background_color）。"""
    style_name = pygments_style(theme_id, prefer_dark)
    try:
        style = get_style_by_name(style_name)
        bg = getattr(style, 'background_color', None)
        if bg:
            return bg if str(bg).startswith('#') else '#' + str(bg)
    except Exception:
        pass
    return '#0d1117' if prefer_dark else '#f6f8fa'

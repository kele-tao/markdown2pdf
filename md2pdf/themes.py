"""排版模板体系。

模板 = 一组排版参数（字号 / 字体 / 边距 / 行距 / 颜色）+ 版式规则（分页、目录、页眉页脚）。
- 内置模板：论文 / 商务报告 / 技术文档 / 简洁通用（另有经典默认）。
- 自定义模板：JSON 文件落在 user_templates/*.json，结构相同，可在界面上另存/微调。
- 新增模板不改核心代码：加一个 JSON 或在此处追加一条即可。
"""
import json
import logging
import os
import re
from typing import Dict, List, Optional

from .config import USER_THEME_DIR

log = logging.getLogger(__name__)

BUILTIN_THEMES: Dict[str, dict] = {
    'academic': {
        'id': 'academic',
        'label': {'zh': '学术论文', 'en': 'Academic Paper'},
        'description': {'zh': '宋体正文 + 居中标题 + 自动目录，适合论文与课程报告', 'en': 'Serif body, centered headings, auto TOC'},
        'style': {
            'font_family': '"Times New Roman", "SimSun", "Noto Serif CJK SC", "Source Han Serif SC", serif',
            'font_size': '12pt',
            'page_margin': '2.54cm',
            'line_height': '1.75',
            'text_align': 'justify',
            'text_color': '#111111',
            'heading_color': '#111111',
            'link_color': '#1a3f8f',
            'accent_color': '#1a3f8f',
            'code_theme': 'github',
            'h1_page_break': False,
            'auto_toc': True,
            'toc_depth': 3,
            'show_page_number': True,
            'page_number_format': '— {page} —',
            'heading_align': 'center',
            'title_page': True,
        },
        'css': """
h1 { text-align: center; font-size: 20pt; margin: 2.2em 0 1.4em; letter-spacing: .04em; }
h2 { font-size: 15pt; margin-top: 1.8em; border-bottom: 1px solid #d8dde3; padding-bottom: .25em; }
h3 { font-size: 13pt; }
p { text-indent: 2em; margin: 0 0 .9em; }
p:first-of-type { text-indent: 0; }
blockquote { border-left: 3px solid #c8ced6; background: #fafbfc; color: #444; }
table { font-size: .94em; }
""",
    },
    'report': {
        'id': 'report',
        'label': {'zh': '商务报告', 'en': 'Business Report'},
        'description': {'zh': '无衬线正文 + 品牌色标题 + 页眉页脚，适合合同、制度、方案', 'en': 'Sans-serif body, brand accents, header/footer'},
        'style': {
            'font_family': '"Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif',
            'font_size': '11.5pt',
            'page_margin': '2.2cm',
            'line_height': '1.7',
            'text_align': 'left',
            'text_color': '#1f2328',
            'heading_color': '#0f172a',
            'link_color': '#1d4ed8',
            'accent_color': '#1d4ed8',
            'code_theme': 'github',
            'h1_page_break': True,
            'auto_toc': True,
            'show_page_number': True,
            'page_number_format': '{page} / {total}',
            'header_rule': True,
        },
        'css': """
h1 { font-size: 22pt; margin: 0 0 1.2em; padding-bottom: .35em; border-bottom: 3px solid var(--accent); }
h2 { font-size: 15.5pt; margin-top: 1.9em; padding-left: .5em; border-left: 4px solid var(--accent); }
h3 { font-size: 13pt; color: #334155; }
table { font-size: .93em; }
thead th { background: #eef2ff; }
blockquote { border-left: 4px solid var(--accent); background: #f5f7ff; }
""",
    },
    'tech': {
        'id': 'tech',
        'label': {'zh': '技术文档', 'en': 'Technical Doc'},
        'description': {'zh': '等宽代码 + 行号 + 紧凑排版，适合 README、接口文档', 'en': 'Monospace code, line numbers, compact layout'},
        'style': {
            'font_family': '"Microsoft YaHei", "Noto Sans CJK SC", "PingFang SC", sans-serif',
            'font_size': '10.5pt',
            'page_margin': '2cm',
            'line_height': '1.65',
            'text_align': 'left',
            'text_color': '#1f2328',
            'heading_color': '#0b1220',
            'link_color': '#0b6bcb',
            'accent_color': '#0b6bcb',
            'code_theme': 'github',
            'code_line_numbers': True,
            'h1_page_break': False,
            'auto_toc': True,
            'show_page_number': True,
            'page_number_format': '{page} / {total}',
        },
        'css': """
h1 { font-size: 19pt; margin: 1.6em 0 .8em; }
h2 { font-size: 14.5pt; margin-top: 1.6em; border-bottom: 1px solid #e2e8f0; padding-bottom: .2em; }
h3 { font-size: 12.5pt; }
code { font-size: .88em; }
pre { font-size: .86em; }
table { font-size: .88em; }
""",
    },
    'minimal': {
        'id': 'minimal',
        'label': {'zh': '简洁通用', 'en': 'Minimal'},
        'description': {'zh': '克制留白 + 细线分隔，适合日常文档与交付物', 'en': 'Whitespace-driven minimal layout'},
        'style': {
            'font_family': '"PingFang SC", "Microsoft YaHei", "Noto Sans CJK SC", "Helvetica Neue", sans-serif',
            'font_size': '11pt',
            'page_margin': '2.6cm',
            'line_height': '1.8',
            'text_align': 'left',
            'text_color': '#24292f',
            'heading_color': '#111418',
            'link_color': '#24292f',
            'accent_color': '#6b7280',
            'code_theme': 'github',
            'h1_page_break': False,
            'auto_toc': False,
            'show_page_number': True,
            'page_number_format': '{page}',
        },
        'css': """
h1 { font-size: 21pt; font-weight: 600; margin: 0 0 1.4em; }
h2 { font-size: 15pt; font-weight: 600; margin-top: 2em; }
h3 { font-size: 12.5pt; color: #4b5563; }
hr { border: none; border-top: 1px solid #e5e7eb; margin: 2em 0; }
blockquote { border-left: 2px solid #d1d5db; background: transparent; color: #4b5563; }
table { font-size: .94em; }
""",
    },
    'classic': {
        'id': 'classic',
        'label': {'zh': '经典默认', 'en': 'Classic'},
        'description': {'zh': '兼容老版本的默认排版，稳妥通用', 'en': 'Legacy default layout'},
        'style': {
            'font_family': '"Times New Roman", "Noto Serif CJK SC", "Source Han Serif SC", "Songti SC", serif',
            'font_size': '12pt',
            'page_margin': '2.54cm',
            'line_height': '1.75',
            'text_align': 'justify',
            'text_color': '#333333',
            'heading_color': '#000000',
            'link_color': '#0d6efd',
            'accent_color': '#0d6efd',
            'code_theme': 'github',
            'h1_page_break': False,
            'auto_toc': False,
        },
        'css': '',
    },
}

DEFAULT_THEME = 'classic'
# 兼容旧前端预设名
_ALIASES = {
    'default': 'classic',
    'paper': 'classic',
    'modern': 'minimal',
    'elegant': 'academic',
    'academic': 'academic',
    'report': 'report',
    'biz': 'report',
    'tech': 'tech',
    'minimal': 'minimal',
    'classic': 'classic',
}

_ID_RE = re.compile(r'^[a-z0-9_-]{1,32}$')


def list_themes() -> List[dict]:
    """返回内置 + 自定义模板的元数据（不含 CSS，供前端展示）。"""
    out = []
    for tid, theme in BUILTIN_THEMES.items():
        out.append({
            'id': tid,
            'label': theme['label'],
            'description': theme['description'],
            'builtin': True,
            'style': {k: v for k, v in theme['style'].items()},
        })
    for theme in _load_user_themes():
        out.append({
            'id': theme['id'],
            'label': theme.get('label', {'zh': theme['id'], 'en': theme['id']}),
            'description': theme.get('description', {'zh': '自定义模板', 'en': 'Custom template'}),
            'builtin': False,
            'style': theme.get('style', {}),
        })
    return out


def _load_user_themes() -> List[dict]:
    themes = []
    if not os.path.isdir(USER_THEME_DIR):
        return themes
    for name in sorted(os.listdir(USER_THEME_DIR)):
        if not name.endswith('.json'):
            continue
        path = os.path.join(USER_THEME_DIR, name)
        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            tid = str(data.get('id') or os.path.splitext(name)[0])
            if not _ID_RE.match(tid) or tid in BUILTIN_THEMES:
                continue
            data['id'] = tid
            themes.append(data)
        except (OSError, json.JSONDecodeError, TypeError) as e:
            log.warning('自定义模板 %s 读取失败: %s', name, e)
    return themes


def get_theme(theme_id: Optional[str]) -> dict:
    """取模板定义；未知 / 空 → 默认模板。"""
    tid = _ALIASES.get((theme_id or '').strip().lower(), (theme_id or '').strip().lower())
    if tid in BUILTIN_THEMES:
        return BUILTIN_THEMES[tid]
    for theme in _load_user_themes():
        if theme['id'] == tid:
            merged = dict(BUILTIN_THEMES[DEFAULT_THEME])
            merged.update(theme)
            merged.setdefault('style', {})
            return merged
    return BUILTIN_THEMES[DEFAULT_THEME]


def resolve_style(style_options: Optional[dict]) -> dict:
    """把「模板 + 用户微调」合并成最终生效的样式字典。"""
    from .config import DEFAULT_STYLE
    opts = dict(style_options or {})
    theme = get_theme(opts.get('theme'))
    merged = dict(DEFAULT_STYLE)
    merged.update(theme.get('style') or {})
    for key, value in opts.items():
        if value is None:
            continue
        # 空字符串对文本类字段是有效值（清空页眉），但对选择类字段无意义
        if isinstance(value, str) and value == '' and key not in (
                'header_text', 'footer_text', 'watermark_text', 'image_max_height'):
            continue
        merged[key] = value
    merged['theme'] = theme.get('id', DEFAULT_THEME)
    merged['theme_css'] = theme.get('css', '')
    return merged


def save_user_theme(payload: dict) -> dict:
    """保存自定义模板到 user_templates/<id>.json。"""
    tid = str(payload.get('id') or '').strip().lower()
    if not _ID_RE.match(tid):
        raise ValueError('模板 id 只能包含小写字母、数字、下划线和短横线（1-32 位）')
    if tid in BUILTIN_THEMES:
        raise ValueError(f'{tid} 是内置模板 id，请换一个名字')
    data = {
        'id': tid,
        'label': payload.get('label') or {'zh': tid, 'en': tid},
        'description': payload.get('description') or {'zh': '自定义模板', 'en': 'Custom template'},
        'style': payload.get('style') or {},
        'css': payload.get('css') or '',
    }
    os.makedirs(USER_THEME_DIR, exist_ok=True)
    path = os.path.join(USER_THEME_DIR, f'{tid}.json')
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return data


def delete_user_theme(theme_id: str) -> bool:
    tid = (theme_id or '').strip().lower()
    if not _ID_RE.match(tid) or tid in BUILTIN_THEMES:
        return False
    path = os.path.join(USER_THEME_DIR, f'{tid}.json')
    if os.path.isfile(path):
        os.remove(path)
        return True
    return False

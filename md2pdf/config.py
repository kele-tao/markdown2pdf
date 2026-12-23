"""集中配置：路径、限制、默认值。

所有可调项优先从环境变量读取，便于 Docker / 白标部署时不改代码。
业务白标（产品名、LOGO、主题色、版权）在 config/brand.json 中维护。
"""
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT_DIR = os.path.join(BASE_DIR, 'output')
TEMPLATE_DIR = os.path.join(BASE_DIR, 'templates')
STATIC_DIR = os.path.join(BASE_DIR, 'static')
CONFIG_DIR = os.path.join(BASE_DIR, 'config')
VENDOR_DIR = os.path.join(STATIC_DIR, 'vendor')
THEME_DIR = os.path.join(BASE_DIR, 'themes')
USER_THEME_DIR = os.path.join(BASE_DIR, 'user_templates')
DATA_DIR = os.path.join(BASE_DIR, 'data')

for _d in (OUTPUT_DIR, CONFIG_DIR, THEME_DIR, USER_THEME_DIR, DATA_DIR):
    os.makedirs(_d, exist_ok=True)


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, '').strip() or default)
    except (TypeError, ValueError):
        return default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name, '').strip().lower()
    if not raw:
        return default
    return raw in ('1', 'true', 'yes', 'on')


# ============ 上传 & 任务 ============
MAX_UPLOAD_MB = _env_int('MD2PDF_MAX_UPLOAD_MB', 100)
MAX_CONTENT_LENGTH = MAX_UPLOAD_MB * 1024 * 1024

# ZIP 解压后允许的最大膨胀比（防 zip bomb）
MAX_UNCOMPRESS_RATIO = _env_int('MD2PDF_MAX_UNCOMPRESS_RATIO', 10)
MAX_TOTAL_UNCOMPRESS_MB = _env_int('MD2PDF_MAX_TOTAL_UNCOMPRESS_MB', 1024)
MAX_ZIP_ENTRIES = _env_int('MD2PDF_MAX_ZIP_ENTRIES', 5000)
MAX_FILE_COUNT = _env_int('MD2PDF_MAX_FILE_COUNT', 200)

# 直接粘贴 Markdown 文本的大小上限（字节，按 UTF-8 计）；与 ZIP 上传同一套任务流水线
MAX_PASTE_BYTES = _env_int('MD2PDF_MAX_TEXT_KB', 2048) * 1024
PASTE_DEFAULT_NAME = 'document.md'

# 任务清理：超过 N 秒的任务目录会被清扫
TASK_TTL_SECONDS = _env_int('MD2PDF_TASK_TTL_SECONDS', 7 * 24 * 60 * 60)

# 并发与排队
MAX_CONCURRENT_TASKS = _env_int('MD2PDF_MAX_CONCURRENT', 3)
MAX_QUEUE_SIZE = _env_int('MD2PDF_MAX_QUEUE', 100)
QUEUE_POLL_INTERVAL = 0.5

# 单个转换超时（秒）
CONVERSION_TIMEOUT = _env_int('MD2PDF_CONVERSION_TIMEOUT', 180)
PREVIEW_TIMEOUT = _env_int('MD2PDF_PREVIEW_TIMEOUT', 90)

# 渲染引擎：chromium（默认，无头浏览器） / weasyprint（降级） / auto
RENDER_ENGINE = os.environ.get('MD2PDF_RENDER_ENGINE', 'auto').strip().lower()
# 允许 chromium 不可用时静默降级（默认允许，但结果中会标注引擎）
ALLOW_ENGINE_FALLBACK = _env_bool('MD2PDF_ALLOW_ENGINE_FALLBACK', True)

# 允许的文件扩展名
ALLOWED_MD_EXTS = {'.md', '.markdown'}
ALLOWED_WORD_EXTS = {'.docx', '.doc'}
ALLOWED_ZIP_EXTS = {'.zip'}

# ============ 排版默认值 ============
DEFAULT_STYLE = {
    'theme': 'paper',                # 内置模板 id
    'font_family': '"Microsoft YaHei", "Noto Sans CJK SC", "Source Han Sans SC", "PingFang SC", sans-serif',
    'font_size': '12pt',
    'page_margin': '2.54cm',
    'line_height': '1.75',
    'text_align': 'justify',
    'text_color': '#1f2328',
    'heading_color': '#11161c',
    'link_color': '#1d4ed8',
    'accent_color': '#1d4ed8',
    # 代码
    'code_theme': 'github',          # 深色主题自动切到 dark 变体
    'code_line_numbers': False,
    'code_wrap': True,
    # 数学公式
    'enable_math': True,
    # 页眉页脚
    'header_text': '',
    'header_align': 'center',
    'footer_text': '',
    'show_page_number': True,
    'page_number_format': '{page} / {total}',
    'page_number_position': 'bottom-center',
    'header_footer_font_size': '9pt',
    # 分页
    'h1_page_break': False,
    'avoid_heading_orphan': True,
    'avoid_block_split': True,
    # 图片
    'image_max_width': '100%',
    'image_max_height': '',
    'image_quality': 85,
    # 目录 / 水印 / 输出
    'auto_toc': False,
    'toc_depth': 3,
    'watermark_text': '',
    'watermark_opacity': 0.08,
    'watermark_angle': -30,
    'watermark_size': '48pt',
    'merge_into_single': False,
    # 兼容旧字段
    'enable_mathjax': True,
}

# 跨平台字体
PLATFORM_FONTS = {
    'Windows': 'Microsoft YaHei',
    'Darwin': 'PingFang SC',
    'Linux': 'Noto Sans CJK SC',
}
FALLBACK_FONT = 'Noto Sans CJK SC'

# 服务
DEFAULT_HOST = os.environ.get('MD2PDF_HOST', '0.0.0.0')
DEFAULT_PORT = _env_int('MD2PDF_PORT', 5000)

# WebSocket 推送间隔（秒）
WS_PUSH_INTERVAL = 0.5

# 引擎可执行文件探测（Windows / macOS / Linux）
SOFFICE_CANDIDATES = [
    os.environ.get('MD2PDF_SOFFICE', ''),
    'soffice', 'libreoffice',
    r'C:\\Program Files\\LibreOffice\\program\\soffice.exe',
    r'C:\\Program Files (x86)\\LibreOffice\\program\\soffice.exe',
    '/Applications/LibreOffice.app/Contents/MacOS/soffice',
    '/usr/bin/soffice', '/usr/local/bin/soffice',
]

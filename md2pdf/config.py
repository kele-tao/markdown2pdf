"""集中配置：路径、限制、默认值。"""
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT_DIR = os.path.join(BASE_DIR, 'output')
TEMPLATE_DIR = os.path.join(BASE_DIR, 'templates')
STATIC_DIR = os.path.join(BASE_DIR, 'static')

os.makedirs(OUTPUT_DIR, exist_ok=True)

# 上传 & 任务
MAX_UPLOAD_MB = 100
MAX_CONTENT_LENGTH = MAX_UPLOAD_MB * 1024 * 1024

# ZIP 解压后允许的最大膨胀比（防 zip bomb）
# 100MB 的 zip 解压后最大 1GB
MAX_UNCOMPRESS_RATIO = 10
MAX_TOTAL_UNCOMPRESS_MB = 1024  # 解压后总大小不超过 1GB

# 任务清理：超过 N 秒的任务目录会被清扫
TASK_TTL_SECONDS = 24 * 60 * 60  # 24h

# 单个 pandoc/weasyprint 转换超时（秒）
CONVERSION_TIMEOUT = 180

# 允许的文件扩展名
ALLOWED_MD_EXTS = {'.md', '.markdown'}
ALLOWED_WORD_EXTS = {'.docx', '.doc'}
ALLOWED_ZIP_EXTS = {'.zip'}

# 默认样式
DEFAULT_STYLE = {
    'font_family': '"Times New Roman", "Noto Serif CJK SC", "Source Han Serif SC", serif',
    'font_size': '12pt',
    'page_margin': '2.54cm',
    'line_height': '1.75',
    'text_align': 'justify',
    'text_color': '#333333',
    'heading_color': '#000000',
    'link_color': '#0d6efd',
    'code_theme': 'kate',
    # 新增
    'enable_mathjax': True,        # 启用数学公式渲染
    'header_text': '',             # 页眉文字
    'header_align': 'center',      # 页眉对齐
    'footer_text': '',             # 页脚文字
    'show_page_number': True,      # 显示页码
    'page_number_format': '第 {page} 页 / 共 {total} 页',  # 页码格式
    'image_max_width': '100%',     # 图片最大宽度
    'image_max_height': '',        # 图片最大高度（空 = 不限）
    'image_quality': 85,           # 图片压缩质量（暂未实现 JPEG 重编码，作为占位）
}

# 跨平台字体：Word 转换时根据系统自动选
PLATFORM_FONTS = {
    'Windows': 'Microsoft YaHei',
    'Darwin': 'PingFang SC',
    'Linux': 'Noto Sans CJK SC',
}
# 兜底（必装项）
FALLBACK_FONT = 'Noto Sans CJK SC'

# 服务端口（Docker 容器内 5000，对外暴露 8000）
DEFAULT_HOST = '0.0.0.0'
DEFAULT_PORT = 5000

# WebSocket 推送间隔（秒）
WS_PUSH_INTERVAL = 0.5

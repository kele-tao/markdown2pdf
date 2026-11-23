"""白标配置：单一配置文件 config/brand.json 承载产品名 / LOGO / 主题色 / 版权 / API Key。"""
import copy
import json
import logging
import os
import threading

from .config import CONFIG_DIR, MAX_CONCURRENT_TASKS, MAX_QUEUE_SIZE, MAX_UPLOAD_MB, CONVERSION_TIMEOUT

log = logging.getLogger(__name__)

BRAND_FILE = os.path.join(CONFIG_DIR, 'brand.json')

DEFAULTS = {
    'product_name': 'md2pdf',
    'product_name_en': 'md2pdf',
    'tagline': '文档 → 高质量 PDF 工作台',
    'tagline_en': 'Documents to beautifully typeset PDF',
    'logo_text': 'M',
    'logo_url': '',
    'theme_color': '#1d4ed8',
    'copyright': '© 2025 md2pdf',
    'copyright_en': '© 2025 md2pdf',
    'support_url': '',
    'docs_url': '',
    'max_upload_mb': MAX_UPLOAD_MB,
    'max_concurrent_tasks': MAX_CONCURRENT_TASKS,
    'max_queue_size': MAX_QUEUE_SIZE,
    'conversion_timeout': CONVERSION_TIMEOUT,
    'api_keys': [],
    'features': {
        'word_mode': True, 'watermark': True, 'auto_toc': True,
        'merge': True, 'api': True, 'custom_templates': True,
    },
}

_lock = threading.RLock()
_cache = None


def _read_file() -> dict:
    try:
        with open(BRAND_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError('brand.json 必须是 JSON 对象')
        return data
    except FileNotFoundError:
        return {}
    except (json.JSONDecodeError, ValueError) as e:
        log.warning('config/brand.json 解析失败，使用默认白标配置: %s', e)
        return {}


def load(refresh: bool = False) -> dict:
    """读取白标配置（带缓存，缺失字段用默认值补齐）。"""
    global _cache
    with _lock:
        if _cache is not None and not refresh:
            return copy.deepcopy(_cache)
        data = copy.deepcopy(DEFAULTS)
        raw = _read_file()
        for k, v in raw.items():
            if k == 'features' and isinstance(v, dict):
                data['features'].update(v)
            else:
                data[k] = v
        if not isinstance(data.get('api_keys'), list):
            data['api_keys'] = []
        _cache = data
        return copy.deepcopy(data)


def public_brand() -> dict:
    """给前端用的白标字段（不含 API Key 等敏感信息）。"""
    b = load()
    return {
        'product_name': b.get('product_name'),
        'product_name_en': b.get('product_name_en'),
        'tagline': b.get('tagline'),
        'tagline_en': b.get('tagline_en'),
        'logo_text': b.get('logo_text'),
        'logo_url': b.get('logo_url'),
        'theme_color': b.get('theme_color'),
        'copyright': b.get('copyright'),
        'copyright_en': b.get('copyright_en'),
        'support_url': b.get('support_url'),
        'docs_url': b.get('docs_url'),
        'features': b.get('features', {}),
        'max_upload_mb': b.get('max_upload_mb'),
    }


def save(patch: dict) -> dict:
    """合并写入白标配置（保留未知字段）。"""
    with _lock:
        raw = _read_file()
        for k, v in (patch or {}).items():
            if k == 'features' and isinstance(v, dict):
                raw.setdefault('features', {})
                raw['features'].update(v)
            else:
                raw[k] = v
        os.makedirs(os.path.dirname(BRAND_FILE), exist_ok=True)
        tmp = BRAND_FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(raw, f, ensure_ascii=False, indent=2)
        os.replace(tmp, BRAND_FILE)
        return load(refresh=True)


def get_api_key(key: str):
    """查找启用的 API Key，返回其配置（含名称与额度）；不存在返回 None。"""
    if not key:
        return None
    for item in load().get('api_keys', []):
        if str(item.get('key')) == str(key) and item.get('enabled', True):
            return item
    return None

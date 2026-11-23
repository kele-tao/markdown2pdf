"""API Key 鉴权与调用额度统计（按天）。

密钥在 config/brand.json 的 api_keys 中配置；额度统计落在 data/api_usage.json，
无数据库依赖，便于私有化迁移。
"""
import json
import logging
import os
import threading
import time
from functools import wraps

from flask import jsonify, request

from .branding import get_api_key
from .config import DATA_DIR
from .errors import E_QUOTA_EXCEEDED, E_UNAUTHORIZED, suggestion_for

log = logging.getLogger(__name__)

USAGE_FILE = os.path.join(DATA_DIR, 'api_usage.json')
_usage_lock = threading.Lock()

# 本地 UI 调试放行的来源（同源页面请求不带 key）
LOCAL_HOSTS = {'127.0.0.1', '::1', 'localhost'}


def _today() -> str:
    return time.strftime('%Y-%m-%d')


def _load_usage() -> dict:
    try:
        with open(USAGE_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _save_usage(data: dict) -> None:
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        tmp = USAGE_FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, USAGE_FILE)
    except OSError as e:
        log.warning('写入 API 用量失败: %s', e)


def usage_snapshot() -> dict:
    """当前所有 key 的用量（脱敏，不含密钥明文）。"""
    with _usage_lock:
        data = _load_usage()
    day = _today()
    out = []
    for key_cfg in _all_keys():
        key = str(key_cfg.get('key') or '')
        entry = (data.get(key) or {}).get(day) or {}
        out.append({
            'name': key_cfg.get('name') or '未命名',
            'key_preview': (key[:4] + '****' + key[-4:]) if len(key) > 8 else '****',
            'quota_per_day': key_cfg.get('quota_per_day', 0),
            'used_today': entry.get('count', 0),
            'last_used': entry.get('last_used', ''),
            'enabled': key_cfg.get('enabled', True),
        })
    return {'date': day, 'keys': out}


def _all_keys() -> list:
    from .branding import load
    return load().get('api_keys', [])


def _bump(key: str) -> int:
    day = _today()
    with _usage_lock:
        data = _load_usage()
        entry = data.setdefault(key, {})
        today = entry.setdefault(day, {'count': 0, 'last_used': ''})
        today['count'] = int(today.get('count', 0)) + 1
        today['last_used'] = time.strftime('%Y-%m-%d %H:%M:%S')
        # 只保留最近 40 天
        for old in sorted(entry.keys())[:-40]:
            entry.pop(old, None)
        _save_usage(data)
        return today['count']


def _extract_key() -> str:
    return (request.headers.get('X-API-Key')
            or request.args.get('api_key')
            or (request.headers.get('Authorization', '') or '').replace('Bearer ', '').strip())


def check_api_key(require: bool = True):
    """校验 API Key。返回 (ok, key_cfg, error_response)。"""
    key = _extract_key()
    if not key:
        if not require:
            return True, None, None
        return False, None, (jsonify({
            'ok': False,
            'error': '缺少 API Key',
            'message': '缺少 API Key',
            'code': E_UNAUTHORIZED,
            'suggestion': suggestion_for(E_UNAUTHORIZED),
        }), 401)
    cfg = get_api_key(key)
    if not cfg:
        return False, None, (jsonify({
            'ok': False,
            'error': 'API Key 无效',
            'message': 'API Key 无效或已停用',
            'code': E_UNAUTHORIZED,
            'suggestion': '请核对密钥，或在 config/brand.json 中启用该密钥。',
        }), 401)
    quota = int(cfg.get('quota_per_day') or 0)
    if quota > 0:
        with _usage_lock:
            used = ((_load_usage().get(key) or {}).get(_today()) or {}).get('count', 0)
        if used >= quota:
            return False, cfg, (jsonify({
                'ok': False,
                'error': '今日额度已用完',
                'message': f'今日调用额度已用完（{used}/{quota}）',
                'code': E_QUOTA_EXCEEDED,
                'suggestion': suggestion_for(E_QUOTA_EXCEEDED),
            }), 429)
    return True, cfg, None


def require_api_key(view):
    """装饰器：API 端点鉴权。"""
    @wraps(view)
    def wrapper(*args, **kwargs):
        ok, cfg, err = check_api_key(require=True)
        if not ok:
            return err
        request.api_key = _extract_key()
        request.api_key_cfg = cfg
        if request.api_key:
            used = _bump(request.api_key)
            request.api_usage = used
        return view(*args, **kwargs)
    return wrapper

"""任务状态管理：内存 + JSON 持久化 + 线程安全 + 自动清理。

设计：
- 每个任务目录 output/<task_id>/ 下保存 task.json，服务重启后状态可恢复；
- 内存中保存可变的日志缓冲（轮询 / WebSocket 增量消费）；
- 所有写操作走 _lock；磁盘写入在锁外原子替换，避免阻塞。
"""
import json
import logging
import os
import shutil
import threading
import time
import uuid
from typing import Optional

from .config import OUTPUT_DIR, TASK_TTL_SECONDS

log = logging.getLogger(__name__)

_tasks: dict = {}
_lock = threading.RLock()

# 状态机
STATE_PREPARING = 'PREPARING'
STATE_READY = 'READY'
STATE_EMPTY = 'EMPTY'
STATE_QUEUED = 'QUEUED'
STATE_RUNNING = 'RUNNING'
STATE_SUCCESS = 'SUCCESS'
STATE_FAILURE = 'FAILURE'
STATE_CANCELLED = 'CANCELLED'
TERMINAL_STATES = (STATE_SUCCESS, STATE_FAILURE, STATE_CANCELLED)
ACTIVE_STATES = (STATE_QUEUED, STATE_RUNNING, STATE_PREPARING)

_PERSIST_FIELDS = (
    'id', 'mode', 'state', 'progress', 'created_at', 'updated_at', 'error', 'error_code',
    'suggestion', 'result_url', 'result_files', 'style_options', 'engine', 'stats',
    'title', 'mode_label', 'cancelled', 'duration', 'total_pages', 'success_count',
    'fail_count', 'source_count',
)


def create(mode: str, **extra) -> str:
    """创建新任务，返回 task_id。"""
    task_id = str(uuid.uuid4())
    task_dir = os.path.join(OUTPUT_DIR, task_id)
    try:
        os.makedirs(os.path.join(task_dir, 'source'), exist_ok=True)
        os.makedirs(os.path.join(task_dir, 'result'), exist_ok=True)
    except OSError as e:
        log.error('Failed to create task dir %s: %s', task_dir, e)
        raise

    now = time.time()
    with _lock:
        _tasks[task_id] = {
            'id': task_id,
            'task_dir': task_dir,
            'mode': mode,
            'state': STATE_PREPARING,
            'progress': 0,
            'logs': [],
            'created_at': now,
            'updated_at': now,
            **extra,
        }
    persist(task_id)
    return task_id


def get(task_id: str) -> Optional[dict]:
    """获取任务信息（浅拷贝，防止外部改内存）。"""
    with _lock:
        v = _tasks.get(task_id)
        if not v:
            return None
        copy = dict(v)
        copy['logs'] = list(v.get('logs') or [])
        return copy


def all_tasks() -> list:
    """所有任务（历史页用），按创建时间倒序。"""
    with _lock:
        items = [dict(v) for v in _tasks.values()]
    for item in items:
        item.pop('logs', None)
        item.pop('task_dir', None)
    items.sort(key=lambda t: t.get('created_at') or 0, reverse=True)
    return items


def update(task_id: str, state: Optional[str] = None, progress: Optional[int] = None,
           log: Optional[str] = None, error: Optional[str] = None,
           error_code: Optional[str] = None, suggestion: Optional[str] = None,
           result_url: Optional[str] = None, result_files: Optional[list] = None,
           is_diag: bool = False, persist_now: bool = True, **extra) -> None:
    with _lock:
        if task_id not in _tasks:
            return
        t = _tasks[task_id]
        if state is not None:
            t['state'] = state
        if progress is not None:
            t['progress'] = max(0, min(100, int(progress)))
        if log is not None:
            t.setdefault('logs', []).append({'log': log, 'is_diag': is_diag})
            if len(t['logs']) > 400:  # 防止内存无限增长
                t['logs'] = t['logs'][-200:]
        if error is not None:
            t.setdefault('logs', []).append({'log': f'❌ 任务失败: {error}', 'is_diag': False})
            t['error'] = error
            if error_code:
                t['error_code'] = error_code
            if suggestion:
                t['suggestion'] = suggestion
        if result_url is not None:
            t['result_url'] = result_url
        if result_files is not None:
            t['result_files'] = result_files
        for key, value in extra.items():
            if value is not None:
                t[key] = value
        t['updated_at'] = time.time()
    if persist_now:
        persist(task_id)


def get_and_clear_logs(task_id: str) -> list:
    """取日志并清空（前端轮询 / WebSocket 用）。"""
    with _lock:
        t = _tasks.get(task_id)
        if not t:
            return []
        logs = t.get('logs') or []
        t['logs'] = []
        return list(logs)


def task_dir(task_id: str) -> Optional[str]:
    """任务根目录（必须已存在于磁盘）。"""
    t = get(task_id)
    if not t:
        return None
    tdir = t.get('task_dir')
    if not tdir or not os.path.isdir(tdir):
        return None
    return tdir


def source_dir(task_id: str) -> Optional[str]:
    td = task_dir(task_id)
    return os.path.join(td, 'source') if td else None


def result_dir(task_id: str) -> Optional[str]:
    td = task_dir(task_id)
    return os.path.join(td, 'result') if td else None


def zip_path(task_id: str) -> Optional[str]:
    td = task_dir(task_id)
    return os.path.join(td, f'converted_{task_id[:8]}.zip') if td else None


# ======================================================================
# 持久化
# ======================================================================

_persist_locks: dict = {}


def _task_json(task_id: str, t: dict) -> str:
    tdir = t.get('task_dir')
    return os.path.join(tdir, 'task.json') if tdir else ''


def persist(task_id: str) -> None:
    """把任务元数据写入 <task_dir>/task.json（原子替换）。"""
    with _lock:
        t = _tasks.get(task_id)
        if not t:
            return
        path = _task_json(task_id, t)
        payload = {k: t.get(k) for k in _PERSIST_FIELDS if k in t}
        payload['id'] = task_id
        payload['version'] = 1
        logs = t.get('logs') or []
        payload['log_tail'] = [l['log'] for l in logs[-30:]]
    if not path:
        return
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
    except OSError:
        return
    tmp = path + '.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False, indent=1, default=str)
    except OSError as e:  # 磁盘满 / 权限问题不应影响转换
        log.warning('任务 %s 持久化失败: %s', task_id, e)
        return
    # Windows: 并发读取时 os.replace 可能短暂失败，重试几次
    for attempt in range(5):
        try:
            os.replace(tmp, path)
            return
        except OSError as e:
            if not os.path.isdir(os.path.dirname(path)):
                return  # 任务目录已被删除（测试 / 清理），无需告警
            if attempt == 4:
                log.warning('任务 %s 持久化失败: %s', task_id, e)
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                return
            time.sleep(0.02 * (attempt + 1))


def load_task(task_id: str) -> Optional[dict]:
    """直接从磁盘读取任务元数据（内存未命中时）。"""
    path = os.path.join(OUTPUT_DIR, task_id, 'task.json')
    if not os.path.isfile(path):
        return None
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        data['task_dir'] = os.path.join(OUTPUT_DIR, task_id)
        data.setdefault('logs', [])
        return data
    except (OSError, json.JSONDecodeError) as e:
        log.warning('读取任务 %s 失败: %s', task_id, e)
        return None


def recover_from_disk() -> int:
    """启动时从磁盘恢复所有任务（task.json 优先，其次按结果 ZIP 推断）。"""
    if not os.path.isdir(OUTPUT_DIR):
        return 0
    recovered = 0
    with _lock:
        known = {os.path.realpath(t['task_dir']) for t in _tasks.values() if t.get('task_dir')}

    for entry in os.listdir(OUTPUT_DIR):
        full = os.path.join(OUTPUT_DIR, entry)
        if not os.path.isdir(full):
            continue
        if os.path.realpath(full) in known:
            continue
        try:
            uuid.UUID(entry)
        except (ValueError, AttributeError):
            continue

        meta = load_task(entry)
        if meta:
            meta['task_dir'] = full
            if meta.get('state') in ACTIVE_STATES:
                # 上次进程被杀：标记为中断，可重跑
                meta['state'] = STATE_FAILURE
                meta['error'] = '服务重启导致任务中断'
                meta['error_code'] = 'task_interrupted'
                meta['suggestion'] = '可在历史任务中点击「重跑」继续转换'
            meta.setdefault('logs', [])
            meta['recovered'] = True
            with _lock:
                _tasks[entry] = meta
            recovered += 1
            continue

        # 老数据（无 task.json）：按结果 ZIP 推断
        zip_file = os.path.join(full, f'converted_{entry[:8]}.zip')
        if not os.path.isfile(zip_file):
            continue
        mode = 'markdown'
        src = os.path.join(full, 'source')
        if os.path.isdir(src):
            for _dp, _dn, fn in os.walk(src):
                if any(f.lower().endswith(('.docx', '.doc')) for f in fn):
                    mode = 'word'
                    break
        try:
            mtime = os.path.getmtime(zip_file)
            with _lock:
                _tasks[entry] = {
                    'task_dir': full,
                    'mode': mode,
                    'state': STATE_SUCCESS,
                    'progress': 100,
                    'logs': [{'log': f'[recovered] 从磁盘恢复（{time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(mtime))}）',
                              'is_diag': True}],
                    'created_at': mtime,
                    'updated_at': mtime,
                    'result_url': f'/download/{entry}',
                    'recovered': True,
                }
            recovered += 1
        except Exception as e:
            log.warning('Recover failed for %s: %s', entry, e)

    return recovered


# ======================================================================
# 清理
# ======================================================================

def cleanup_expired() -> int:
    """清扫超过 TTL 的终态任务（内存 + 磁盘）。"""
    now = time.time()
    with _lock:
        expired = [
            tid for tid, t in _tasks.items()
            if now - t.get('created_at', now) > TASK_TTL_SECONDS
            and t.get('state') not in (STATE_QUEUED, STATE_RUNNING)
        ]
    removed = 0
    for tid in expired:
        with _lock:
            t = _tasks.pop(tid, None)
        tdir = (t or {}).get('task_dir')
        if tdir and os.path.isdir(tdir):
            try:
                shutil.rmtree(tdir, ignore_errors=True)
                removed += 1
            except Exception as e:
                log.warning('Cleanup failed for %s: %s', tdir, e)
    return removed


def delete_task(task_id: str) -> bool:
    """删除任务（内存 + 目录）。用于历史页删除。"""
    with _lock:
        t = _tasks.pop(task_id, None)
    tdir = (t or {}).get('task_dir') or os.path.join(OUTPUT_DIR, task_id)
    if tdir and os.path.isdir(tdir):
        shutil.rmtree(tdir, ignore_errors=True)
    return bool(t) or os.path.isdir(tdir)


def cleanup_all_orphans() -> int:
    """启动时清扫：磁盘上没有 task.json 且不在内存中的残留目录。

    必须在 recover_from_disk() 之后调用，否则会误删可恢复的任务。
    """
    if not os.path.isdir(OUTPUT_DIR):
        return 0
    removed = 0
    with _lock:
        live = {os.path.realpath(t['task_dir']) for t in _tasks.values() if t.get('task_dir')}
    for entry in os.listdir(OUTPUT_DIR):
        full = os.path.join(OUTPUT_DIR, entry)
        if not os.path.isdir(full):
            continue
        if os.path.realpath(full) in live:
            continue
        if os.path.isfile(os.path.join(full, 'task.json')):
            continue  # 可恢复任务，别删
        try:
            shutil.rmtree(full, ignore_errors=True)
            removed += 1
        except Exception as e:
            log.warning('Orphan cleanup failed for %s: %s', full, e)
    return removed

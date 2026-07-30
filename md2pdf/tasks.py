"""任务状态管理：内存存储 + 线程安全 + 自动清理。"""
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
_lock = threading.Lock()


def create(mode: str) -> str:
    """创建新任务，返回 task_id。"""
    task_id = str(uuid.uuid4())
    task_dir = os.path.join(OUTPUT_DIR, task_id)
    try:
        os.makedirs(os.path.join(task_dir, 'source'), exist_ok=True)
        os.makedirs(os.path.join(task_dir, 'result'), exist_ok=True)
    except OSError as e:
        log.error('Failed to create task dir %s: %s', task_dir, e)
        raise

    with _lock:
        _tasks[task_id] = {
            'task_dir': task_dir,
            'mode': mode,
            'state': 'PREPARING',
            'progress': 0,
            'logs': [],
            'created_at': time.time(),
        }
    return task_id


def get(task_id: str) -> Optional[dict]:
    """获取任务信息（拷贝）。"""
    with _lock:
        v = _tasks.get(task_id)
        return dict(v) if v else None


def update(task_id: str, state: Optional[str] = None, progress: Optional[int] = None,
           log: Optional[str] = None, error: Optional[str] = None,
           error_code: Optional[str] = None, suggestion: Optional[str] = None,
           result_url: Optional[str] = None, result_files: Optional[list] = None,
           is_diag: bool = False) -> None:
    with _lock:
        if task_id not in _tasks:
            return
        t = _tasks[task_id]
        if state is not None:
            t['state'] = state
        if progress is not None:
            t['progress'] = max(0, min(100, int(progress)))
        if log is not None:
            t['logs'].append({'log': log, 'is_diag': is_diag})
        if error is not None:
            t['logs'].append({'log': f"\u274c 任务失败: {error}", 'is_diag': False})
            t['error'] = error
            if error_code:
                t['error_code'] = error_code
            if suggestion:
                t['suggestion'] = suggestion
        if result_url is not None:
            t['result_url'] = result_url
        if result_files is not None:
            t['result_files'] = result_files


def get_and_clear_logs(task_id: str) -> list:
    """取日志并清空（前端轮询/WebSocket 用）。"""
    with _lock:
        t = _tasks.get(task_id)
        if not t:
            return []
        logs = t['logs']
        t['logs'] = []
        return list(logs)


def cleanup_expired() -> int:
    """清扫超过 TTL 的任务（同时删磁盘目录和内存条目）。"""
    now = time.time()
    removed = 0
    with _lock:
        expired = [tid for tid, t in _tasks.items() if now - t.get('created_at', now) > TASK_TTL_SECONDS]
    for tid in expired:
        with _lock:
            t = _tasks.get(tid)
            tdir = t.get('task_dir') if t else None
            if tid in _tasks:
                _tasks.pop(tid, None)
        if tdir and os.path.isdir(tdir):
            try:
                shutil.rmtree(tdir, ignore_errors=True)
                removed += 1
            except Exception as e:
                log.warning('Cleanup failed for %s: %s', tdir, e)
    return removed


def cleanup_all_orphans() -> int:
    """启动时清扫：磁盘上所有非当前 in-memory 任务的目录（单点失败不影响其他）。"""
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
        try:
            shutil.rmtree(full, ignore_errors=True)
            removed += 1
        except Exception as e:
            log.warning('Orphan cleanup failed for %s: %s', full, e)
    return removed


def recover_from_disk() -> int:
    """启动时恢复：扫描磁盘上残留的已完成任务，重新加入内存。

    场景：服务器重启后，前端用 sessionStorage 里的 task_id 来查询，
    如果内存里没有就 404。这里把磁盘上还有 zip 的任务恢复出来。

    Returns:
        恢复的任务数
    """
    if not os.path.isdir(OUTPUT_DIR):
        return 0
    import time as _time
    recovered = 0
    with _lock:
        known_dirs = {os.path.realpath(t['task_dir']) for t in _tasks.values() if t.get('task_dir')}

    for entry in os.listdir(OUTPUT_DIR):
        full = os.path.join(OUTPUT_DIR, entry)
        if not os.path.isdir(full):
            continue
        if os.path.realpath(full) in known_dirs:
            continue

        # 检查是否是 uuid 目录
        try:
            uuid.UUID(entry)
        except (ValueError, AttributeError):
            continue

        # 找结果 zip
        zip_name = f"converted_{entry[:8]}.zip"
        zip_path = os.path.join(full, zip_name)
        if not os.path.isfile(zip_path):
            continue

        # 推断 mode（从 source 目录的文件名）
        src = os.path.join(full, 'source')
        mode = 'markdown'
        if os.path.isdir(src):
            for dp, _, fn in os.walk(src):
                for f in fn:
                    if f.lower().endswith(('.docx', '.doc')):
                        mode = 'word'
                        break

        try:
            mtime = os.path.getmtime(zip_path)
            with _lock:
                _tasks[entry] = {
                    'task_dir': full,
                    'mode': mode,
                    'state': 'SUCCESS',
                    'progress': 100,
                    'logs': [{'log': f'[recovered] 从磁盘恢复（{_time.strftime("%Y-%m-%d %H:%M:%S", _time.localtime(mtime))}）', 'is_diag': True}],
                    'created_at': mtime,
                    'result_url': f'/download/{entry}',
                    'recovered': True,
                }
            recovered += 1
        except Exception as e:
            log.warning('Recover failed for %s: %s', entry, e)

    return recovered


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

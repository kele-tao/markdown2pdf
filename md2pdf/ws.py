"""WebSocket 推送：替代轮询，实时推送任务状态。"""
import json
import logging
import time

from flask_sock import Sock

from . import tasks

sock = Sock()
log = logging.getLogger(__name__)


def _status_payload(task_id: str) -> dict:
    info = tasks.get(task_id) or tasks.load_task(task_id) or {}
    return {
        'type': 'progress',
        'task_id': task_id,
        'state': info.get('state', 'UNKNOWN'),
        'progress': info.get('progress', 0),
        'logs': tasks.get_and_clear_logs(task_id),
        'error': info.get('error'),
        'error_code': info.get('error_code'),
        'suggestion': info.get('suggestion'),
        'result_url': info.get('result_url'),
        'result_files': info.get('result_files', []),
        'engine': info.get('engine'),
        'duration': info.get('duration'),
        'total_pages': info.get('total_pages'),
        'success_count': info.get('success_count'),
        'fail_count': info.get('fail_count'),
    }


def _send(ws, task_id: str) -> bool:
    try:
        ws.send(json.dumps(_status_payload(task_id), ensure_ascii=False))
        return True
    except Exception:
        return False


@sock.route('/ws/<task_id>')
def ws_progress(ws, task_id: str):
    """WebSocket 端点：实时推送任务状态，终态后自动关闭。"""
    log.info('WS connected: task=%s', task_id)
    try:
        if not _send(ws, task_id):
            return
        while True:
            info = tasks.get(task_id) or tasks.load_task(task_id)
            if not info:
                try:
                    ws.send(json.dumps({'type': 'error', 'error': '任务不存在'}, ensure_ascii=False))
                except Exception:
                    pass
                break
            if not _send(ws, task_id):
                break
            if info.get('state') in tasks.TERMINAL_STATES:
                time.sleep(0.1)
                _send(ws, task_id)
                break
            time.sleep(0.4)
    except Exception as e:
        log.warning('WS error: %s', e)
    finally:
        log.info('WS disconnected: task=%s', task_id)

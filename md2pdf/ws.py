"""WebSocket 推送：替代轮询，实时推送任务状态。"""
import json
import logging
import threading
import time

from flask import current_app
from flask_sock import Sock

from . import tasks

sock = Sock()
log = logging.getLogger(__name__)


def _send_status(ws, task_id: str, last_log_idx: int = 0):
    """推送一次当前状态给 ws。"""
    info = tasks.get(task_id) or {}
    logs = tasks.get_and_clear_logs(task_id)
    payload = {
        'type': 'progress',
        'state': info.get('state', 'UNKNOWN'),
        'progress': info.get('progress', 0),
        'logs': logs,
        'error': info.get('error'),
        'error_code': info.get('error_code'),
        'suggestion': info.get('suggestion'),
        'result_url': info.get('result_url'),
        'result_files': info.get('result_files', []),
    }
    try:
        ws.send(json.dumps(payload, ensure_ascii=False))
    except Exception:
        return False
    return True


@sock.route('/ws/<task_id>')
def ws_progress(ws, task_id: str):
    """WebSocket 端点：实时推送任务状态。"""
    log.info('WS connected: task=%s', task_id)
    try:
        # 立即推一次当前状态
        if not _send_status(ws, task_id):
            return

        # 然后循环推，直到任务结束或客户端断开
        while True:
            info = tasks.get(task_id)
            if not info:
                try:
                    ws.send(json.dumps({'type': 'error', 'error': '任务不存在'}, ensure_ascii=False))
                except Exception:
                    pass
                break

            state = info.get('state', 'UNKNOWN')
            # 推一次
            if not _send_status(ws, task_id):
                break

            # 终态后多推一次确保客户端收到
            if state in ('SUCCESS', 'FAILURE'):
                time.sleep(0.1)
                _send_status(ws, task_id)
                break

            time.sleep(0.5)
    except Exception as e:
        log.warning('WS error: %s', e)
    finally:
        log.info('WS disconnected: task=%s', task_id)

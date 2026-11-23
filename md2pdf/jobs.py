
"""任务调度：并发上限 + 排队 + 取消（真中止）。

结构：
    JobQueue.submit(task_id)  入队（超过 MAX_QUEUE 直接拒绝，错误码 queue_full）
    JobQueue.cancel(task_id)  排队中 → 立刻出队并标记 CANCELLED；
                              运行中 → 置取消标记（worker 在文件间 / 渲染步骤间中止，
                              Word 转换直接 kill soffice 子进程）
    JobQueue.stats()          运行中 / 排队中数量，供 /api/system 展示
"""
import collections
import logging
import threading
import time

from .config import MAX_CONCURRENT_TASKS, MAX_QUEUE_SIZE, QUEUE_POLL_INTERVAL
from .errors import AppError, E_QUEUE_FULL, E_TASK_CANCELLED, E_TASK_NOT_FOUND, suggestion_for
from . import tasks

log = logging.getLogger(__name__)


class Cancelled(Exception):
    """任务被用户取消。"""


class JobQueue:
    def __init__(self, workers: int = None, max_queue: int = None):
        self.workers = max(1, int(workers or MAX_CONCURRENT_TASKS))
        self.max_queue = max(1, int(max_queue or MAX_QUEUE_SIZE))
        self._queue = collections.deque()
        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        self._running = {}          # task_id -> started_at
        self._cancelled = set()     # 需要中止的 task_id
        self._threads = []
        self._started = False
        self._runner = None

    # ------------------------------------------------------------------
    def start(self, runner) -> None:
        """启动工作线程。runner(task_id, style_options) 为实际转换函数。"""
        with self._lock:
            if self._started:
                self._runner = runner
                return
            self._runner = runner
            self._started = True
            for i in range(self.workers):
                t = threading.Thread(target=self._loop, name=f'md2pdf-job-{i}', daemon=True)
                t.start()
                self._threads.append(t)
        log.info('任务队列已启动：并发上限 %d，队列上限 %d', self.workers, self.max_queue)

    # ------------------------------------------------------------------
    def submit(self, task_id: str, style_options: dict) -> int:
        with self._cond:
            if len(self._queue) >= self.max_queue:
                raise AppError(E_QUEUE_FULL, '转换队列已满',
                               suggestion_for(E_QUEUE_FULL), status=429)
            self._queue.append((task_id, dict(style_options or {})))
            position = len(self._queue)
            self._cond.notify()
        tasks.update(task_id, state=tasks.STATE_QUEUED, progress=0,
                     log=f'已加入转换队列（第 {position} 位）', persist_now=False)
        tasks.persist(task_id)
        return position

    # ------------------------------------------------------------------
    def cancel(self, task_id: str) -> dict:
        """取消任务。返回 {cancelled: bool, running: bool}。"""
        with self._cond:
            for i, (tid, _opt) in enumerate(self._queue):
                if tid == task_id:
                    del self._queue[i]
                    self._cancelled.add(tid)
                    queued = True
                    break
            else:
                queued = False
            running = task_id in self._running
            if running:
                self._cancelled.add(task_id)
        if not queued and not running:
            info = tasks.get(task_id)
            if not info:
                raise AppError(E_TASK_NOT_FOUND, '任务不存在', '请刷新历史列表', status=404)
            if info.get('state') in tasks.TERMINAL_STATES:
                raise AppError(E_TASK_CANCELLED, '任务已结束，无需取消',
                               '可在历史任务中重新运行', status=409)
        if queued:
            tasks.update(task_id, state=tasks.STATE_CANCELLED, error='任务已取消',
                         error_code=E_TASK_CANCELLED, suggestion=suggestion_for(E_TASK_CANCELLED),
                         log='任务已取消（排队中直接移除）')
        return {'cancelled': True, 'running': running}

    def is_cancelled(self, task_id: str) -> bool:
        with self._lock:
            return task_id in self._cancelled

    def clear_cancel(self, task_id: str) -> None:
        with self._lock:
            self._cancelled.discard(task_id)

    # ------------------------------------------------------------------
    def stats(self) -> dict:
        with self._lock:
            return {
                'workers': self.workers,
                'running': len(self._running),
                'queued': len(self._queue),
                'max_queue': self.max_queue,
                'running_tasks': list(self._running.keys()),
            }

    # ------------------------------------------------------------------
    def _loop(self) -> None:
        while True:
            with self._cond:
                while not self._queue:
                    self._cond.wait(timeout=QUEUE_POLL_INTERVAL)
                task_id, style_options = self._queue.popleft()
                if task_id in self._cancelled:
                    self._cancelled.discard(task_id)
                    tasks.update(task_id, state=tasks.STATE_CANCELLED, error='任务已取消',
                                 error_code=E_TASK_CANCELLED, persist_now=True)
                    continue
                self._running[task_id] = time.time()
            try:
                if self._runner:
                    self._runner(task_id, style_options)
            except Exception as e:  # pragma: no cover - runner 内部已兜底
                log.exception('任务 %s 执行异常', task_id)
                tasks.update(task_id, state=tasks.STATE_FAILURE, error=str(e)[:200],
                             error_code='internal_error')
            finally:
                with self._lock:
                    self._running.pop(task_id, None)
                    self._cancelled.discard(task_id)


queue = JobQueue()


def start(runner):
    queue.start(runner)


def submit(task_id: str, style_options: dict) -> int:
    return queue.submit(task_id, style_options)


def cancel(task_id: str) -> dict:
    return queue.cancel(task_id)


def is_cancelled(task_id: str) -> bool:
    return queue.is_cancelled(task_id)


def stats() -> dict:
    return queue.stats()

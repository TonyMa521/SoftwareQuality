"""按 Cursor workspace 串行（或限并发）执行 Agent 任务的共享队列。"""
from __future__ import annotations

import threading
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Callable


_FINISHED_KEEP = 50

_lock = threading.Lock()
_executors: dict[str, tuple[ThreadPoolExecutor, int]] = {}
_tasks: list[dict[str, Any]] = []


def get_cursor_agent_executor(
    workspace_dir: str,
    max_workers: int = 1,
) -> ThreadPoolExecutor:
    """返回 workspace 专属线程池，避免同一工作区任务并发互相干扰。"""
    workers = max(1, min(2, int(max_workers or 1)))
    workspace_key = str(Path(workspace_dir).resolve())
    with _lock:
        existing = _executors.get(workspace_key)
        if existing is not None and existing[1] == workers:
            return existing[0]
        if existing is not None:
            existing[0].shutdown(wait=False)
        executor = ThreadPoolExecutor(
            max_workers=workers,
            thread_name_prefix="cursor_agent",
        )
        _executors[workspace_key] = (executor, workers)
        return executor


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def submit_cursor_task(
    workspace_dir: str,
    max_workers: int,
    scene: str,
    title: str,
    fn: Callable[..., Any],
    /,
    *args: Any,
    **kwargs: Any,
) -> Future:
    """提交到 workspace 公用队列并登记，供任务队列看板查看。

    shortcut: 登记只在进程内，重启后清空；要保留历史时再落库。
    """
    entry: dict[str, Any] = {
        "id": uuid.uuid4().hex,
        "scene": scene,
        "title": title,
        "status": "queued",
        "queued_at": _now(),
        "started_at": None,
        "finished_at": None,
    }

    def _run() -> Any:
        with _lock:
            entry.update(status="running", started_at=_now())
        status = "failed"
        try:
            result = fn(*args, **kwargs)
            status = "finished"
            return result
        finally:
            with _lock:
                entry.update(status=status, finished_at=_now())

    executor = get_cursor_agent_executor(workspace_dir, max_workers)
    with _lock:
        future = executor.submit(_run)
        _tasks.append(entry)
        finished = [t for t in _tasks if t["finished_at"]]
        for old in finished[:-_FINISHED_KEEP]:
            _tasks.remove(old)
    return future


def queue_snapshot() -> dict[str, Any]:
    """当前登记的任务（按入队顺序）和各 workspace 并发上限之和。"""
    with _lock:
        return {
            "max_workers": sum(workers for _, workers in _executors.values()),
            "tasks": [dict(t) for t in _tasks],
        }

"""CaseGen SQLite：cg_job / cg_upload。"""
from __future__ import annotations

import logging
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class CaseGenDb:
    def __init__(self, sqlite_path: str) -> None:
        self._path = Path(sqlite_path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def ensure_schema(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS cg_job (
                      id INTEGER PRIMARY KEY AUTOINCREMENT,
                      title TEXT NOT NULL DEFAULT '',
                      submitter TEXT NOT NULL DEFAULT '',
                      status TEXT NOT NULL DEFAULT 'queued',
                      upload_dir TEXT NOT NULL DEFAULT '',
                      log_path TEXT NOT NULL DEFAULT '',
                      artifact_dir TEXT NOT NULL DEFAULT '',
                      feishu_url TEXT NOT NULL DEFAULT '',
                      error_message TEXT NOT NULL DEFAULT '',
                      created_at TEXT NOT NULL,
                      started_at TEXT,
                      finished_at TEXT
                    );
                    CREATE TABLE IF NOT EXISTS cg_upload (
                      id INTEGER PRIMARY KEY AUTOINCREMENT,
                      job_id INTEGER,
                      kind TEXT NOT NULL,
                      filename TEXT NOT NULL,
                      stored_path TEXT NOT NULL,
                      content_type TEXT NOT NULL DEFAULT '',
                      size INTEGER NOT NULL DEFAULT 0,
                      created_at TEXT NOT NULL
                    );
                    """
                )
                conn.commit()
                logger.info("CaseGenDb schema ready path=%s", self._path)
            finally:
                conn.close()

    def create_job(
        self,
        *,
        title: str,
        submitter: str,
        upload_dir: str,
        log_path: str = "",
    ) -> int:
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.execute(
                    """
                    INSERT INTO cg_job (title, submitter, status, upload_dir, log_path, created_at)
                    VALUES (?, ?, 'queued', ?, ?, ?)
                    """,
                    (title, submitter, upload_dir, log_path, _now()),
                )
                conn.commit()
                return int(cur.lastrowid)
            finally:
                conn.close()

    def update_job(self, job_id: int, **fields: Any) -> None:
        if not fields:
            return
        cols = []
        vals: List[Any] = []
        for k, v in fields.items():
            cols.append(f"{k} = ?")
            vals.append(v)
        vals.append(job_id)
        sql = f"UPDATE cg_job SET {', '.join(cols)} WHERE id = ?"
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(sql, vals)
                conn.commit()
            finally:
                conn.close()

    def get_job(self, job_id: int) -> Optional[Dict[str, Any]]:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute("SELECT * FROM cg_job WHERE id = ?", (job_id,)).fetchone()
                return dict(row) if row else None
            finally:
                conn.close()

    def list_jobs(self, limit: int = 50) -> List[Dict[str, Any]]:
        lim = max(1, min(200, int(limit)))
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    "SELECT * FROM cg_job ORDER BY id DESC LIMIT ?",
                    (lim,),
                ).fetchall()
                return [dict(r) for r in rows]
            finally:
                conn.close()

    def add_upload(
        self,
        *,
        job_id: Optional[int],
        kind: str,
        filename: str,
        stored_path: str,
        content_type: str = "",
        size: int = 0,
    ) -> int:
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.execute(
                    """
                    INSERT INTO cg_upload (job_id, kind, filename, stored_path, content_type, size, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (job_id, kind, filename, stored_path, content_type, size, _now()),
                )
                conn.commit()
                return int(cur.lastrowid)
            finally:
                conn.close()

"""需求上传 → Cursor Agent 生成用例。"""
from __future__ import annotations

import logging
import os
import shutil
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.core.config import CursorTestcaseGenConfig, settings
from infrastructure.cursor.cursor_agent_cli import (
    build_prompt,
    ensure_output_dirs,
    find_recent_iteration_dir,
    has_new_artifacts,
    resolve_agent_bin,
    run_agent_cli,
    write_generation_context,
)
from infrastructure.cursor.cursor_agent_queue import submit_cursor_task
from infrastructure.persistence.casegen_db import CaseGenDb

logger = logging.getLogger(__name__)

ALLOWED_REQ_EXT = {".md", ".txt", ".docx", ".xmind"}


class CaseGenService:
    def __init__(self, cfg: CursorTestcaseGenConfig, db: CaseGenDb) -> None:
        self._cfg = cfg
        self._db = db

    def _validate_runtime(self) -> str:
        if not self._cfg.enabled:
            raise ValueError("cursor_testcase_gen 未启用（enabled=false）")
        api_key = (os.environ.get("CURSOR_API_KEY") or "").strip()
        if not api_key:
            raise ValueError("未设置环境变量 CURSOR_API_KEY")
        resolve_agent_bin(self._cfg.agent_bin)
        ws = Path(self._cfg.workspace_dir)
        ws.mkdir(parents=True, exist_ok=True)
        (ws / "uploads").mkdir(parents=True, exist_ok=True)
        (ws / "iterations").mkdir(parents=True, exist_ok=True)
        return api_key

    def _notify_result(
        self,
        submitter: str,
        success: bool,
        *,
        feishu_url: str = "",
        feishu_error: str = "",
    ) -> None:
        url = (
            (self._cfg.result_webhook_url or "").strip()
            or (os.environ.get("CASEGEN_RESULT_WEBHOOK_URL") or "").strip()
        )
        if not url:
            logger.info("未配置 result_webhook_url，跳过结果推送")
            return
        name = (submitter or "").strip() or "用户"
        if success:
            content = f"提交人{name}您的测试用例已生成，请查收"
            if (feishu_url or "").strip():
                content += f"\n飞书多维表格：[打开]({feishu_url.strip()})"
            elif (feishu_error or "").strip():
                content += f"\n飞书上传失败：{feishu_error.strip()}，请查日志"
        else:
            content = f"提交人{name}您的测试用例生成失败，请检查日志重新生成"
        try:
            import requests

            requests.post(url, json={"msgtype": "markdown", "markdown": {"content": content}}, timeout=15)
            logger.info("用例生成结果已推送: success=%s submitter=%s", success, name)
        except Exception:
            logger.exception("用例生成结果推送失败: success=%s submitter=%s", success, name)

    def _try_export_feishu(
        self,
        artifact_dir: Optional[Path],
        *,
        iteration_name: str,
        submitter: str,
    ) -> tuple[str, str]:
        try:
            from domain.services.feishu_testcase_export_service import (
                try_build_feishu_testcase_export_service,
            )

            svc = try_build_feishu_testcase_export_service()
            if svc is None:
                return "", ""
            result = svc.export_from_artifact_dir(
                artifact_dir,
                iteration_name=iteration_name,
                submitter=submitter,
            )
            if result.ok:
                return result.wiki_url or "", ""
            return "", (result.message or "飞书上传失败")[:200]
        except Exception as e:
            logger.exception("飞书用例上传异常: iteration_name=%s", iteration_name)
            return "", str(e)[:200]

    def _run_job(self, *, api_key: str, job_id: int, prompt: str, log_path: Path, title: str, submitter: str) -> None:
        success = False
        feishu_url = ""
        feishu_error = ""
        artifact_dir: Optional[Path] = None
        err = ""
        iterations_root = Path(self._cfg.workspace_dir) / "iterations"
        started_at = datetime.now()
        t0 = time.monotonic()
        self._db.update_job(job_id, status="running", started_at=started_at.isoformat(timespec="seconds"))
        try:
            logger.info("开始执行生成任务 job_id=%s title=%s log=%s", job_id, title, log_path)
            result = run_agent_cli(
                agent_bin=self._cfg.agent_bin,
                workspace_dir=self._cfg.workspace_dir,
                prompt=prompt,
                log_path=log_path,
                timeout_seconds=self._cfg.timeout_seconds,
                api_key=api_key,
                model=self._cfg.model or None,
                max_reconnect_attempts=self._cfg.max_reconnect_attempts,
                idle_timeout_seconds=self._cfg.idle_timeout_seconds,
            )
            has_files = has_new_artifacts(iterations_root, started_at)
            artifact_dir = find_recent_iteration_dir(self._cfg.workspace_dir, started_at)
            success = (
                (not result.timed_out)
                and (not result.idle_timed_out)
                and (not result.aborted_reconnect)
                and result.returncode == 0
                and has_files
            )
            if success:
                feishu_url, feishu_error = self._try_export_feishu(
                    artifact_dir,
                    iteration_name=title,
                    submitter=submitter,
                )
            else:
                err = (
                    "timed_out"
                    if result.timed_out
                    else "idle_timed_out"
                    if result.idle_timed_out
                    else "aborted_reconnect"
                    if result.aborted_reconnect
                    else f"returncode={result.returncode}"
                    if result.returncode != 0
                    else "no_artifacts"
                )
        except Exception as e:
            logger.exception("生成任务异常 job_id=%s", job_id)
            success = False
            err = str(e)[:500]
        finally:
            self._db.update_job(
                job_id,
                status="success" if success else "failed",
                finished_at=datetime.now().isoformat(timespec="seconds"),
                artifact_dir=str(artifact_dir or ""),
                feishu_url=feishu_url or "",
                error_message=(feishu_error if success and feishu_error else err)[:500],
                log_path=str(log_path),
            )
            self._notify_result(
                submitter,
                success,
                feishu_url=feishu_url,
                feishu_error=feishu_error,
            )
            logger.info(
                "任务结束 job_id=%s success=%s elapsed=%ss",
                job_id,
                success,
                int(time.monotonic() - t0),
            )

    def start_generate(
        self,
        *,
        submitter: str,
        title: str,
        files: List[tuple[str, bytes, str]],
    ) -> Dict[str, Any]:
        """files: list of (filename, content, content_type)."""
        name = (submitter or "").strip()
        if not name:
            raise ValueError("submitter（提交人）不能为空")
        if not files:
            raise ValueError("请至少上传一个需求文件")
        for fname, _content, _ct in files:
            ext = Path(fname).suffix.lower()
            if ext not in ALLOWED_REQ_EXT:
                raise ValueError(f"不支持的文件类型: {fname}，允许 {sorted(ALLOWED_REQ_EXT)}")

        api_key = self._validate_runtime()
        display_title = (title or "").strip() or f"req_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        # 先占位 job 拿 id
        job_id = self._db.create_job(title=display_title, submitter=name, upload_dir="")
        upload_dir = Path(self._cfg.workspace_dir) / "uploads" / str(job_id)
        if upload_dir.exists():
            shutil.rmtree(upload_dir)
        upload_dir.mkdir(parents=True, exist_ok=True)

        for fname, content, ct in files:
            safe = Path(fname).name
            dest = upload_dir / safe
            dest.write_bytes(content)
            self._db.add_upload(
                job_id=job_id,
                kind="requirement",
                filename=safe,
                stored_path=str(dest),
                content_type=ct or "",
                size=len(content),
            )

        _root, logs_dir = ensure_output_dirs(self._cfg.output_dir)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        log_path = logs_dir / f"job{job_id}_{ts}.log"
        self._db.update_job(job_id, upload_dir=str(upload_dir), log_path=str(log_path))

        write_generation_context(
            self._cfg.workspace_dir,
            submitter=name,
            job_id=job_id,
            title=display_title,
            upload_dir=str(upload_dir),
        )
        prompt = build_prompt(
            self._cfg.prompt,
            upload_dir=str(upload_dir),
            submitter=name,
            title=display_title,
        )

        submit_cursor_task(
            self._cfg.workspace_dir,
            self._cfg.max_concurrent,
            "case_gen",
            display_title,
            self._run_job,
            api_key=api_key,
            job_id=job_id,
            prompt=prompt,
            log_path=log_path,
            title=display_title,
            submitter=name,
        )
        logger.info("已入队生成 job_id=%s submitter=%s files=%s", job_id, name, len(files))
        return {
            "job_id": job_id,
            "message": "已加入生成队列",
            "log_path": str(log_path),
            "upload_dir": str(upload_dir),
        }

    def list_jobs(self, limit: int = 50) -> List[Dict[str, Any]]:
        return self._db.list_jobs(limit=limit)

    def get_job(self, job_id: int) -> Dict[str, Any]:
        row = self._db.get_job(job_id)
        if not row:
            raise ValueError(f"任务不存在: {job_id}")
        return row

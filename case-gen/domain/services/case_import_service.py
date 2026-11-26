"""上传已有用例 json/xmind → 解析 → 直写飞书。"""
from __future__ import annotations

import json
import logging
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from infrastructure.persistence.casegen_db import CaseGenDb

logger = logging.getLogger(__name__)


def _flatten_xmind_topics(node: Any, path: List[str], out: List[Dict[str, Any]]) -> None:
    if not isinstance(node, dict):
        return
    title = str(node.get("title") or "").strip()
    topics = node.get("topics") or node.get("children") or []
    next_path = path + ([title] if title else [])
    if not topics and title and len(next_path) >= 2:
        # 叶子：用例名称=末节点，模块=上级，步骤/预期尽量从路径推断
        out.append(
            {
                "用例名称": title,
                "用例所属模块": " / ".join(next_path[:-1]),
                "执行步骤": title,
                "预期结果": "符合需求预期",
            }
        )
        return
    if isinstance(topics, list):
        for ch in topics:
            _flatten_xmind_topics(ch, next_path, out)


def parse_xmind_to_cases(content: bytes) -> List[Dict[str, Any]]:
    from xmindparser import xmind_to_dict

    with tempfile.NamedTemporaryFile(suffix=".xmind", delete=False) as tf:
        tf.write(content)
        path = tf.name
    try:
        sheets = xmind_to_dict(path)
    finally:
        Path(path).unlink(missing_ok=True)
    cases: List[Dict[str, Any]] = []
    if isinstance(sheets, list):
        for sheet in sheets:
            if not isinstance(sheet, dict):
                continue
            topic = sheet.get("topic") or sheet.get("root") or sheet
            _flatten_xmind_topics(topic, [], cases)
    return cases


def parse_cases_payload(filename: str, content: bytes) -> Any:
    name = (filename or "").lower()
    if name.endswith(".json"):
        return json.loads(content.decode("utf-8"))
    if name.endswith(".xmind"):
        return parse_xmind_to_cases(content)
    raise ValueError("仅支持 .json 或 .xmind")


class CaseImportService:
    def __init__(self, db: CaseGenDb) -> None:
        self._db = db

    def import_to_feishu(
        self,
        *,
        filename: str,
        content: bytes,
        content_type: str = "",
        title: str = "",
        submitter: str = "",
    ) -> Dict[str, Any]:
        from domain.services.feishu_testcase_export_service import (
            FeishuExportResult,
            map_json_cases_to_rows,
            try_build_feishu_testcase_export_service,
        )

        raw = parse_cases_payload(filename, content)
        upload_id = self._db.add_upload(
            job_id=None,
            kind="case_import",
            filename=Path(filename).name,
            stored_path="",
            content_type=content_type or "",
            size=len(content),
        )

        svc = try_build_feishu_testcase_export_service()
        if svc is None:
            # 未开飞书时仍解析校验，返回行数
            rows = map_json_cases_to_rows(
                raw,
                iteration_name=title or Path(filename).stem,
                submitter=submitter,
            )
            return {
                "ok": False,
                "upload_id": upload_id,
                "message": "飞书导出未启用或未配置 FEISHU_APP_SECRET / feishu.app_id",
                "parsed_rows": len(rows),
            }

        # 写临时目录复用 export_from_artifact_dir
        tmp = Path(tempfile.mkdtemp(prefix="casegen_import_"))
        json_path = tmp / "testcases.json"
        if isinstance(raw, list):
            json_path.write_text(
                json.dumps({"cases": raw}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        else:
            json_path.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")

        self._db.add_upload(
            job_id=None,
            kind="case_import_store",
            filename="testcases.json",
            stored_path=str(json_path),
            content_type="application/json",
            size=json_path.stat().st_size,
        )

        display = (title or "").strip() or Path(filename).stem
        result: FeishuExportResult = svc.export_from_artifact_dir(
            tmp,
            iteration_name=display,
            submitter=submitter,
        )
        logger.info(
            "用例导入飞书 upload_id=%s ok=%s records=%s",
            upload_id,
            result.ok,
            result.records_written,
        )
        return {
            "ok": result.ok,
            "upload_id": upload_id,
            "message": result.message,
            "wiki_url": result.wiki_url,
            "records_written": result.records_written,
        }

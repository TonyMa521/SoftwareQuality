"""CaseGen 单测：mock，不连飞书 / 不真跑 agent。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from domain.services.case_import_service import parse_cases_payload
from domain.services.feishu_testcase_export_service import map_json_cases_to_rows
from infrastructure.cursor.cursor_agent_cli import build_prompt
from infrastructure.persistence.casegen_db import CaseGenDb


def test_build_prompt_requires_upload_dir():
    with pytest.raises(ValueError):
        build_prompt("生成", upload_dir="")


def test_build_prompt_includes_paths():
    p = build_prompt("生成用例", upload_dir="D:/ws/uploads/1", submitter="甲", title="迭代A")
    assert "uploads/1" in p.replace("\\", "/")
    assert "甲" in p
    assert "迭代A" in p
    assert "requirement-testcase-generation" in p


def test_casegen_db_job_lifecycle(tmp_path: Path):
    db = CaseGenDb(str(tmp_path / "t.db"))
    jid = db.create_job(title="t1", submitter="u", upload_dir="/u/1")
    assert jid >= 1
    db.update_job(jid, status="running", log_path="/tmp/a.log")
    row = db.get_job(jid)
    assert row["status"] == "running"
    assert row["submitter"] == "u"
    items = db.list_jobs()
    assert any(x["id"] == jid for x in items)


def test_map_json_cases_flat_list():
    raw = {
        "cases": [
            {
                "用例名称": "登录成功",
                "执行步骤": "输入账号密码",
                "预期结果": "进入首页",
            }
        ]
    }
    rows = map_json_cases_to_rows(raw, iteration_name="V1", submitter="测")
    assert len(rows) == 1
    assert rows[0]["用例名称"] == "登录成功"
    assert rows[0]["所属迭代（需求）"] == "V1"


def test_parse_cases_json():
    payload = json.dumps({"cases": [{"用例名称": "A", "执行步骤": "1", "预期结果": "ok"}]}).encode()
    raw = parse_cases_payload("a.json", payload)
    rows = map_json_cases_to_rows(raw)
    assert len(rows) == 1

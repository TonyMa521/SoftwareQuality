"""CaseGenPlatform 配置：YAML + 环境变量。"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Optional

import yaml
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class AppDbConfig(BaseModel):
    driver: str = Field("sqlite", description="sqlite")
    sqlite_path: str = Field("data/casegen.db")


class CursorTestcaseGenConfig(BaseModel):
    enabled: bool = True
    agent_bin: str = ""
    workspace_dir: str = "cursor_workspace"
    output_dir: str = "data/cursor-output"
    prompt: str = "根据 uploads 目录中的需求文档生成测试用例"
    model: str = ""
    timeout_seconds: int = 1800
    idle_timeout_seconds: int = 600
    max_concurrent: int = 1
    max_reconnect_attempts: int = 3
    result_webhook_url: str = ""


class FeishuConfig(BaseModel):
    app_id: str = ""
    base_url: str = "https://open.feishu.cn"
    http_timeout: int = 30


class FeishuTestcaseExportConfig(BaseModel):
    enabled: bool = False
    space_id: str = ""
    cases_parent_node_token: str = ""
    template_node_token: str = ""
    template_table_name: str = ""
    month_node_obj_type: str = "docx"
    wiki_link_base: str = ""


class AppSettings(BaseModel):
    title: str = "CaseGenPlatform"
    subtitle: str = "用例生成器"
    app_db: AppDbConfig = Field(default_factory=AppDbConfig)
    cursor_testcase_gen: CursorTestcaseGenConfig = Field(default_factory=CursorTestcaseGenConfig)
    feishu: FeishuConfig = Field(default_factory=FeishuConfig)
    feishu_testcase_export: FeishuTestcaseExportConfig = Field(
        default_factory=FeishuTestcaseExportConfig
    )


class Settings(BaseModel):
    app: AppSettings = Field(default_factory=AppSettings)


def _config_path() -> Path:
    env = (os.environ.get("CONFIG_PATH") or "").strip()
    if env:
        return Path(env)
    local = PROJECT_ROOT / "config.yaml"
    example = PROJECT_ROOT / "config.example.yaml"
    if local.is_file():
        return local
    return example


def _abs_under_root(p: str) -> str:
    path = Path(p)
    if path.is_absolute():
        return str(path)
    return str((PROJECT_ROOT / path).resolve())


def load_settings() -> Settings:
    path = _config_path()
    data: dict[str, Any] = {}
    if path.is_file():
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            if isinstance(raw, dict):
                data = raw
            logger.info("config loaded path=%s", path)
        except Exception:
            logger.exception("config load failed path=%s", path)
    else:
        logger.warning("config missing path=%s, using defaults", path)

    app = data.setdefault("app", {}) if isinstance(data.get("app"), dict) else {}
    if not isinstance(data.get("app"), dict):
        data["app"] = app

    webhook = (os.environ.get("CASEGEN_RESULT_WEBHOOK_URL") or "").strip()
    if webhook:
        tcg = app.setdefault("cursor_testcase_gen", {})
        if isinstance(tcg, dict):
            tcg["result_webhook_url"] = webhook

    settings = Settings.model_validate(data)
    tcg = settings.app.cursor_testcase_gen
    tcg.workspace_dir = _abs_under_root(tcg.workspace_dir)
    tcg.output_dir = _abs_under_root(tcg.output_dir)
    settings.app.app_db.sqlite_path = _abs_under_root(settings.app.app_db.sqlite_path)
    return settings


settings = load_settings()

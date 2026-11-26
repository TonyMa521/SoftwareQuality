"""
用例生成产物写入飞书：复制模板多维表格到当月节点，并批量写入 testcases.json。
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.core.config import FeishuConfig, FeishuTestcaseExportConfig
from infrastructure.feishu.feishu_bitable_openapi import FeishuBitableOpenApi
from infrastructure.feishu.feishu_wiki_openapi import FeishuWikiOpenApi

logger = logging.getLogger(__name__)

# 需求长数字 ID → 短 ID（末 7 位）；兼容标题前缀 [长ID]
_LONG_ID_IN_BRACKETS = re.compile(r"\[(\d{10,})\]")


def to_story_short_id(value: Any) -> str:
    """将需求 ID 规范为短 ID（末 7 位数字）；已是短 ID 则原样返回。"""
    s = str(value or "").strip()
    if not s:
        return ""
    digits = "".join(c for c in s if c.isdigit())
    if len(digits) >= 7:
        return digits[-7:]
    return s[-7:] if len(s) >= 7 else s


def _shorten_ids_in_text(text: str) -> str:
    """标题等文本中的 [长ID] 前缀改为 [短ID]。"""

    def _repl(m: re.Match[str]) -> str:
        return f"[{to_story_short_id(m.group(1))}]"

    return _LONG_ID_IN_BRACKETS.sub(_repl, text)

# 模板目标列（与邻药汇Q项目测试用例模板一致）
TEMPLATE_COLUMNS: Tuple[str, ...] = (
    "需求ID",
    "所属迭代（需求）",
    "用例所属模块",
    "用例名称",
    "前置条件",
    "执行步骤",
    "预期结果",
    "优先级",
    "用例类型",
    "设计人",
    "是否冒烟测试用例",
    "是否添加接口自动化测试用例",
    "是否回归测试用例",
    "备注",
    "执行状态",
    "冒烟执行状态",
    "建议冒烟执行人",
)

# 仅同义键别名，不做业务猜测
_KEY_ALIASES: Dict[str, str] = {
    "name": "用例名称",
    "title": "用例名称",
    "case_name": "用例名称",
    "testcase_name": "用例名称",
    "steps": "执行步骤",
    "step": "执行步骤",
    "execution_steps": "执行步骤",
    "expected": "预期结果",
    "expectation": "预期结果",
    "expected_result": "预期结果",
    "precondition": "前置条件",
    "preconditions": "前置条件",
    "module": "用例所属模块",
    "priority": "优先级",
    "story_id": "需求ID",
    "requirement_id": "需求ID",
    "req_id": "需求ID",
    "type": "用例类型",
    "case_type": "用例类型",
    "designer": "设计人",
    "author": "设计人",
    "remark": "备注",
    "note": "备注",
    "comment": "备注",
    "is_regression": "是否回归测试用例",
    "regression": "是否回归测试用例",
}


_DEFAULTS: Dict[str, str] = {
    "用例类型": "功能",
    "是否冒烟测试用例": "否",
    "是否添加接口自动化测试用例": "否",
    "执行状态": "未执行",
}


@dataclass
class FeishuExportResult:
    ok: bool
    wiki_url: str = ""
    records_written: int = 0
    message: str = ""


def find_testcases_json(artifact_dir: Optional[Path]) -> Optional[Path]:
    """在产物目录及其一级子目录中查找 testcases.json。"""
    if artifact_dir is None:
        return None
    root = Path(artifact_dir)
    if not root.is_dir():
        return None
    direct = root / "testcases.json"
    if direct.is_file():
        return direct
    for p in root.rglob("testcases.json"):
        if p.is_file():
            return p
    return None


def _normalize_cell(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, list):
        parts = [_normalize_cell(x) for x in value]
        texts = [str(x).strip() for x in parts if x is not None and str(x).strip()]
        return "\n".join(texts) if texts else None
    if isinstance(value, dict):
        # 富文本/嵌套：尽量取 text / name
        for k in ("text", "name", "value", "content"):
            if k in value:
                return _normalize_cell(value.get(k))
        return json.dumps(value, ensure_ascii=False)
    s = str(value).strip()
    return s if s else None


def _extract_from_by_requirement_id(by_req: Dict[str, Any]) -> List[Dict[str, Any]]:
    """结构：by_requirement_id / by_story_id -> testpoints -> cases。key 规范为短 ID。"""
    out: List[Dict[str, Any]] = []
    for req_id, block in by_req.items():
        if not isinstance(block, dict):
            continue
        sid = to_story_short_id(req_id)
        for tp in block.get("testpoints") or []:
            if not isinstance(tp, dict):
                continue
            module = (tp.get("title") or "").strip()
            for case in tp.get("cases") or []:
                if not isinstance(case, dict):
                    continue
                enriched = dict(case)
                if sid:
                    enriched["story_id"] = sid
                    enriched.setdefault("requirement_id", sid)
                if module:
                    enriched.setdefault("module", module)
                out.append(enriched)
    return out


def _extract_case_list(raw: Any) -> List[Dict[str, Any]]:
    if isinstance(raw, list):
        return [x for x in raw if isinstance(x, dict)]
    if isinstance(raw, dict):
        for bucket_key in ("by_requirement_id", "by_story_id"):
            bucket = raw.get(bucket_key)
            if isinstance(bucket, dict):
                nested = _extract_from_by_requirement_id(bucket)
                if nested:
                    return nested
        for key in ("cases", "testcases", "items", "data"):
            v = raw.get(key)
            if isinstance(v, list):
                return [x for x in v if isinstance(x, dict)]
        if any(k in raw for k in TEMPLATE_COLUMNS) or any(k in raw for k in _KEY_ALIASES):
            return [raw]
    return []


def map_json_cases_to_rows(
    raw: Any,
    *,
    iteration_name: str = "",
    submitter: str = "",
) -> List[Dict[str, Any]]:
    """
    将 testcases.json 映射为模板中文列字典列表。
    仅写入能关联上的字段；无「用例名称」的行跳过。
    """
    cases = _extract_case_list(raw)
    rows: List[Dict[str, Any]] = []
    skipped = 0
    for case in cases:
        mapped: Dict[str, Any] = {}
        # 1) 中文列名直接命中
        for col in TEMPLATE_COLUMNS:
            if col in case:
                cell = _normalize_cell(case.get(col))
                if cell is not None:
                    mapped[col] = cell
        # 2) 别名
        for src, dest in _KEY_ALIASES.items():
            if dest in mapped:
                continue
            if src in case:
                cell = _normalize_cell(case.get(src))
                if cell is not None:
                    mapped[dest] = cell
            else:
                # 大小写不敏感
                for ck, cv in case.items():
                    if isinstance(ck, str) and ck.lower() == src.lower():
                        cell = _normalize_cell(cv)
                        if cell is not None:
                            mapped[dest] = cell
                        break
        # 回归：模板选项为「回归/否」，不是「是/否」
        if "是否回归测试用例" in mapped:
            v = str(mapped["是否回归测试用例"]).strip()
            if v in ("是", "true", "True", "1", "回归"):
                mapped["是否回归测试用例"] = "回归"
            elif v in ("否", "false", "False", "0"):
                mapped["是否回归测试用例"] = "否"
        # 默认与上下文回填（设计人多为单选固定名单，不在此强行写入 submitter）
        if "所属迭代（需求）" not in mapped and (iteration_name or "").strip():
            mapped["所属迭代（需求）"] = iteration_name.strip()
        for k, v in _DEFAULTS.items():
            mapped.setdefault(k, v)
        # 需求ID / 用例名称中的长 ID 一律截短
        if "需求ID" in mapped and mapped["需求ID"] is not None:
            mapped["需求ID"] = to_story_short_id(mapped["需求ID"])
        if "用例名称" in mapped and mapped["用例名称"] is not None:
            mapped["用例名称"] = _shorten_ids_in_text(str(mapped["用例名称"]))
        name = mapped.get("用例名称")
        if name is None or not str(name).strip():
            skipped += 1
            continue
        rows.append(mapped)
    if skipped:
        logger.warning("testcases.json 映射跳过无用例名称行: skipped=%s kept=%s", skipped, len(rows))
    return rows


def resolve_iteration_url_from_meta(raw: Any) -> str:
    """若 json.meta 自带 url/link 则原样返回，否则空（飞书 Url 列可选）。"""
    if not isinstance(raw, dict):
        return ""
    meta = raw.get("meta") if isinstance(raw.get("meta"), dict) else {}
    for key in ("iteration_url", "url", "link", "wiki_url"):
        v = str(meta.get(key) or "").strip()
        if v:
            return v
    return ""


def _coerce_bitable_value(
    field_meta: Dict[str, Any],
    value: Any,
    *,
    iteration_url: str = "",
) -> Any:
    """按飞书字段类型转换写入值；不合法则返回 None（跳过该列）。"""
    if value is None:
        return None
    name = (field_meta.get("field_name") or "").strip()
    ui = (field_meta.get("ui_type") or "").strip()
    ftype = field_meta.get("type")
    # Url
    if ui == "Url" or ftype == 15:
        text = str(value).strip()
        link = (iteration_url or "").strip()
        if not link:
            return None
        return {"text": text or link, "link": link}
    # SingleSelect
    if ui == "SingleSelect" or ftype == 3:
        opts = {
            (o.get("name") or "").strip()
            for o in ((field_meta.get("property") or {}).get("options") or [])
            if isinstance(o, dict)
        }
        s = str(value).strip()
        if name == "是否回归测试用例":
            if s in ("是", "true", "True", "1", "回归"):
                s = "回归"
            elif s in ("否", "false", "False", "0"):
                s = "否"
        if name == "是否冒烟测试用例" and s in ("是", "冒烟"):
            s = "冒烟"
        if name == "是否添加接口自动化测试用例" and s in ("是", "自动化"):
            s = "自动化"
        if s not in opts:
            logger.debug("跳过非法单选值: field=%s value=%s", name, s)
            return None
        return s
    return value


class FeishuTestcaseExportService:
    def __init__(
        self,
        export_cfg: FeishuTestcaseExportConfig,
        feishu_cfg: FeishuConfig,
        app_secret: str,
    ) -> None:
        self._cfg = export_cfg
        self._wiki = FeishuWikiOpenApi(
            app_id=feishu_cfg.app_id,
            app_secret=app_secret,
            base_url=feishu_cfg.base_url,
            timeout=feishu_cfg.http_timeout,
        )
        self._bitable = FeishuBitableOpenApi(
            token_cache=self._wiki.token_cache,
            base_url=feishu_cfg.base_url,
            timeout=max(feishu_cfg.http_timeout, 60),
        )

    def ensure_month_node(self) -> Dict[str, Any]:
        """定位或创建标题为 YYYY.MM 的当月节点。"""
        title = datetime.now().strftime("%Y.%m")
        space_id = self._cfg.space_id
        parent = self._cfg.cases_parent_node_token
        children = self._wiki.list_all_nodes_under_parent(space_id, parent)
        for n in children:
            if (n.get("title") or "").strip() == title:
                logger.info("飞书当月节点已存在: title=%s node=%s", title, n.get("node_token"))
                return n
        node = self._wiki.create_node(
            space_id,
            obj_type=self._cfg.month_node_obj_type or "docx",
            parent_node_token=parent,
            title=title,
        )
        logger.info("飞书已创建当月节点: title=%s node=%s", title, node.get("node_token"))
        return node

    def resolve_table_id(self, app_token: str) -> str:
        tables = self._bitable.list_all_tables(app_token)
        if not tables:
            raise RuntimeError(f"多维表格无数据表: app_token={app_token}")
        want = (self._cfg.template_table_name or "").strip()
        if want:
            for t in tables:
                name = (t.get("name") or "").strip()
                if name == want:
                    tid = t.get("table_id")
                    if tid:
                        return str(tid)
        tid = tables[0].get("table_id")
        if not tid:
            raise RuntimeError("多维表格首张表缺少 table_id")
        logger.info(
            "使用数据表: name=%s table_id=%s (wanted=%s)",
            tables[0].get("name"),
            tid,
            want or "(any)",
        )
        return str(tid)

    def wait_bitable_ready(self, app_token: str, *, retries: int = 12, sleep_sec: float = 2.0) -> str:
        """复制刚完成时 bitable 可能未就绪，重试 list_tables 直至成功。"""
        last_err: Optional[Exception] = None
        for i in range(max(1, retries)):
            try:
                return self.resolve_table_id(app_token)
            except Exception as e:
                last_err = e
                msg = str(e)
                logger.warning(
                    "等待多维表格就绪: attempt=%s/%s app=%s err=%s",
                    i + 1,
                    retries,
                    app_token[:16],
                    msg[:160],
                )
                time.sleep(sleep_sec)
        raise RuntimeError(f"多维表格复制后未就绪: {last_err}")

    def _filter_fields_for_bitable(
        self,
        rows: List[Dict[str, Any]],
        fields_meta: List[Dict[str, Any]],
        *,
        iteration_url: str = "",
    ) -> List[Dict[str, Any]]:
        meta_by_name = {
            (f.get("field_name") or "").strip(): f
            for f in fields_meta
            if (f.get("field_name") or "").strip()
        }
        out: List[Dict[str, Any]] = []
        for row in rows:
            fields: Dict[str, Any] = {}
            for k, v in row.items():
                fm = meta_by_name.get(k)
                if not fm:
                    continue
                coerced = _coerce_bitable_value(fm, v, iteration_url=iteration_url)
                if coerced is not None:
                    fields[k] = coerced
            if "用例名称" not in fields:
                continue
            out.append({"fields": fields})
        return out

    def export_from_artifact_dir(
        self,
        artifact_dir: Optional[Path],
        *,
        iteration_name: str,
        submitter: str = "",
        iteration_url: str = "",
    ) -> FeishuExportResult:
        """读取 testcases.json → 当月节点 → 复制模板 → 清空样例 → 写行。"""
        if not self._cfg.enabled:
            return FeishuExportResult(ok=False, message="feishu_testcase_export 未启用")

        json_path = find_testcases_json(artifact_dir)
        if json_path is None:
            msg = f"未找到 testcases.json: artifact_dir={artifact_dir}"
            logger.error(msg)
            return FeishuExportResult(ok=False, message=msg)

        logger.info("读取用例 JSON: path=%s", json_path)
        with open(json_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        rows = map_json_cases_to_rows(
            raw,
            iteration_name=iteration_name,
            submitter=submitter,
        )
        if not rows:
            msg = f"映射后无有效用例行: path={json_path}"
            logger.error(msg)
            return FeishuExportResult(ok=False, message=msg)

        link = (iteration_url or "").strip() or resolve_iteration_url_from_meta(raw)
        title = (iteration_name or "").strip() or f"用例_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        month_node = self.ensure_month_node()
        month_token = str(month_node.get("node_token") or "").strip()
        if not month_token:
            raise RuntimeError("当月节点缺少 node_token")

        copied = self._wiki.copy_node(
            self._cfg.space_id,
            self._cfg.template_node_token,
            target_parent_token=month_token,
            title=title,
        )
        new_node_token = str(copied.get("node_token") or "").strip()
        app_token = str(copied.get("obj_token") or "").strip()
        obj_type = (copied.get("obj_type") or "").strip()
        if obj_type and obj_type != "bitable":
            logger.warning("复制节点 obj_type=%s，期望 bitable", obj_type)
        if not app_token:
            raise RuntimeError("复制模板后缺少 obj_token（bitable app_token）")

        table_id = self.wait_bitable_ready(app_token)
        fields_meta = self._bitable.list_all_fields(app_token, table_id)
        payload = self._filter_fields_for_bitable(
            rows,
            fields_meta,
            iteration_url=link,
        )
        if not payload:
            msg = "过滤表内真实列后无记录可写"
            logger.error(msg)
            return FeishuExportResult(ok=False, message=msg)

        deleted = self._bitable.clear_all_records(app_token, table_id)
        logger.info("已清空模板副本样例行: deleted=%s", deleted)
        written = self._bitable.batch_create_records(app_token, table_id, payload)

        base = (self._cfg.wiki_link_base or "https://sudaornd.feishu.cn/wiki").rstrip("/")
        wiki_url = f"{base}/{new_node_token}" if new_node_token else ""
        logger.info(
            "飞书用例导出成功: title=%s records=%s url=%s",
            title,
            written,
            wiki_url,
        )
        return FeishuExportResult(
            ok=True,
            wiki_url=wiki_url,
            records_written=written,
            message="ok",
        )


def try_build_feishu_testcase_export_service() -> Optional[FeishuTestcaseExportService]:
    """配置齐全且 FEISHU_APP_SECRET 存在时返回服务，否则 None。"""
    from app.core.config import settings

    export_cfg = getattr(settings.app, "feishu_testcase_export", None)
    feishu_cfg = getattr(settings.app, "feishu", None)
    if export_cfg is None or not getattr(export_cfg, "enabled", False):
        return None
    if feishu_cfg is None or not (getattr(feishu_cfg, "app_id", None) or "").strip():
        logger.info("feishu_testcase_export 跳过：未配置 feishu.app_id")
        return None
    secret = (os.environ.get("FEISHU_APP_SECRET") or "").strip()
    if not secret:
        logger.info("feishu_testcase_export 跳过：未设置 FEISHU_APP_SECRET")
        return None
    return FeishuTestcaseExportService(export_cfg, feishu_cfg, secret)

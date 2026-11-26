from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional

import requests

from infrastructure.feishu.feishu_tenant_token import FeishuTenantTokenCache

logger = logging.getLogger(__name__)


class FeishuBitableOpenApi:
    """飞书多维表格 Bitable v1：数据表、字段、记录搜索（分页）。"""

    def __init__(
        self,
        token_cache: FeishuTenantTokenCache,
        base_url: str,
        timeout: int,
    ) -> None:
        self._token_cache = token_cache
        self._base = base_url.rstrip("/")
        self._timeout = timeout

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token_cache.get()}",
            "Content-Type": "application/json; charset=utf-8",
        }

    def _check_body(self, body: Dict[str, Any], ctx: str) -> Dict[str, Any]:
        code = body.get("code")
        if code != 0:
            raise RuntimeError(
                f"Feishu Bitable {ctx} code={code} msg={body.get('msg')}"
            )
        data = body.get("data")
        if not isinstance(data, dict):
            raise RuntimeError(f"Feishu Bitable {ctx} 缺少 data")
        return data

    def _get_json(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        url = f"{self._base}{path}"
        t0 = time.perf_counter()
        resp = requests.get(
            url,
            headers={"Authorization": f"Bearer {self._token_cache.get()}"},
            params=params or {},
            timeout=self._timeout,
        )
        try:
            body = resp.json()
        except Exception:
            resp.raise_for_status()
            raise RuntimeError(f"Feishu Bitable GET {path} 非 JSON 响应 status={resp.status_code}")
        if resp.status_code >= 400 and not isinstance(body, dict):
            resp.raise_for_status()
        # 复制刚完成时可能 HTTP 400 + 业务码，优先解析 body
        if isinstance(body, dict) and "code" in body:
            self._check_body(body, path)
            logger.debug(
                "Feishu Bitable GET %s elapsed_ms=%.0f",
                path,
                (time.perf_counter() - t0) * 1000,
            )
            return body["data"]
        resp.raise_for_status()
        self._check_body(body, path)
        return body["data"]

    def _post_json(
        self,
        path: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        url = f"{self._base}{path}"
        t0 = time.perf_counter()
        resp = requests.post(
            url,
            headers=self._headers(),
            params=params or {},
            json=json_body if json_body is not None else {},
            timeout=self._timeout,
        )
        try:
            body = resp.json()
        except Exception:
            resp.raise_for_status()
            raise RuntimeError(f"Feishu Bitable POST {path} 非 JSON 响应 status={resp.status_code}")
        if isinstance(body, dict) and "code" in body:
            self._check_body(body, path)
            logger.debug(
                "Feishu Bitable POST %s elapsed_ms=%.0f",
                path,
                (time.perf_counter() - t0) * 1000,
            )
            return body["data"]
        resp.raise_for_status()
        self._check_body(body, path)
        return body["data"]

    def list_all_tables(self, app_token: str) -> List[Dict[str, Any]]:
        app = str(app_token).strip()
        out: List[Dict[str, Any]] = []
        page_token: Optional[str] = None
        while True:
            params: Dict[str, Any] = {"page_size": 100}
            if page_token:
                params["page_token"] = page_token
            data = self._get_json(f"/open-apis/bitable/v1/apps/{app}/tables", params)
            items = data.get("items") or []
            if isinstance(items, list):
                out.extend([x for x in items if isinstance(x, dict)])
            if not data.get("has_more"):
                break
            page_token = data.get("page_token")
            if not page_token:
                break
        return out

    def list_all_views(self, app_token: str, table_id: str) -> List[Dict[str, Any]]:
        """GET tables/.../views 分页聚合；项含 view_id、view_name、view_type 等。"""
        app = str(app_token).strip()
        tid = str(table_id).strip()
        out: List[Dict[str, Any]] = []
        page_token: Optional[str] = None
        while True:
            params: Dict[str, Any] = {"page_size": 100}
            if page_token:
                params["page_token"] = page_token
            data = self._get_json(
                f"/open-apis/bitable/v1/apps/{app}/tables/{tid}/views",
                params,
            )
            items = data.get("items") or []
            if isinstance(items, list):
                out.extend([x for x in items if isinstance(x, dict)])
            if not data.get("has_more"):
                break
            page_token = data.get("page_token")
            if not page_token:
                break
        logger.info(
            "Feishu Bitable list_all_views app=%s table=%s count=%s",
            app[:16],
            tid[:16],
            len(out),
        )
        return out

    def list_all_fields(self, app_token: str, table_id: str) -> List[Dict[str, Any]]:
        app = str(app_token).strip()
        tid = str(table_id).strip()
        out: List[Dict[str, Any]] = []
        page_token: Optional[str] = None
        while True:
            params: Dict[str, Any] = {"page_size": 100}
            if page_token:
                params["page_token"] = page_token
            data = self._get_json(
                f"/open-apis/bitable/v1/apps/{app}/tables/{tid}/fields",
                params,
            )
            items = data.get("items") or []
            if isinstance(items, list):
                out.extend([x for x in items if isinstance(x, dict)])
            if not data.get("has_more"):
                break
            page_token = data.get("page_token")
            if not page_token:
                break
        return out

    def search_all_records(
        self,
        app_token: str,
        table_id: str,
        *,
        field_names: Optional[List[str]] = None,
        view_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """POST records/search 全量分页；指定 view_id 时只检索该表格视图下的记录。"""
        app = str(app_token).strip()
        tid = str(table_id).strip()
        out: List[Dict[str, Any]] = []
        page_token: Optional[str] = None
        while True:
            params: Dict[str, Any] = {"page_size": 500}
            if page_token:
                params["page_token"] = page_token
            body: Dict[str, Any] = {}
            vid = (view_id or "").strip()
            if vid:
                body["view_id"] = vid
            if field_names:
                body["field_names"] = field_names
            data = self._post_json(
                f"/open-apis/bitable/v1/apps/{app}/tables/{tid}/records/search",
                params=params,
                json_body=body,
            )
            items = data.get("items") or []
            if isinstance(items, list):
                out.extend([x for x in items if isinstance(x, dict)])
            if not data.get("has_more"):
                break
            page_token = data.get("page_token")
            if not page_token:
                break
        return out

    def batch_create_records(
        self,
        app_token: str,
        table_id: str,
        records: List[Dict[str, Any]],
        *,
        batch_size: int = 500,
    ) -> int:
        """
        POST records/batch_create；records 项形如 {"fields": {...}}。
        返回成功写入条数。
        """
        app = str(app_token).strip()
        tid = str(table_id).strip()
        size = max(1, min(500, int(batch_size)))
        written = 0
        for i in range(0, len(records), size):
            chunk = records[i : i + size]
            self._post_json(
                f"/open-apis/bitable/v1/apps/{app}/tables/{tid}/records/batch_create",
                json_body={"records": chunk},
            )
            written += len(chunk)
            logger.info(
                "Feishu Bitable batch_create app=%s table=%s chunk=%s total_written=%s",
                app[:16],
                tid[:16],
                len(chunk),
                written,
            )
        return written

    def batch_delete_records(
        self,
        app_token: str,
        table_id: str,
        record_ids: List[str],
        *,
        batch_size: int = 500,
    ) -> int:
        """POST records/batch_delete；返回请求删除条数。"""
        app = str(app_token).strip()
        tid = str(table_id).strip()
        ids = [str(x).strip() for x in record_ids if str(x).strip()]
        if not ids:
            return 0
        size = max(1, min(500, int(batch_size)))
        deleted = 0
        for i in range(0, len(ids), size):
            chunk = ids[i : i + size]
            self._post_json(
                f"/open-apis/bitable/v1/apps/{app}/tables/{tid}/records/batch_delete",
                json_body={"records": chunk},
            )
            deleted += len(chunk)
            logger.info(
                "Feishu Bitable batch_delete app=%s table=%s chunk=%s total_deleted=%s",
                app[:16],
                tid[:16],
                len(chunk),
                deleted,
            )
        return deleted

    def clear_all_records(self, app_token: str, table_id: str) -> int:
        """search 全部记录后 batch_delete，用于清空模板副本样例行。"""
        items = self.search_all_records(app_token, table_id)
        ids: List[str] = []
        for it in items:
            rid = it.get("record_id")
            if rid:
                ids.append(str(rid))
        if not ids:
            return 0
        return self.batch_delete_records(app_token, table_id, ids)


def find_field_id_by_name(fields: List[Dict[str, Any]], field_name: str) -> Optional[str]:
    target = (field_name or "").strip()
    for f in fields:
        if (f.get("field_name") or "").strip() == target:
            fid = f.get("field_id")
            if fid:
                return str(fid)
    return None


def get_record_field_cell(
    fields_dict: Dict[str, Any],
    field_id: str,
    field_name: str,
) -> Any:
    """
    从单条记录的 fields 中取目标列。
    飞书 search 返回的 fields 键可能是 field_id（fldxxx）或字段名称，与文档示例一致。
    """
    if not isinstance(fields_dict, dict):
        return None
    fid = (field_id or "").strip()
    if fid and fid in fields_dict:
        return fields_dict[fid]
    fn = (field_name or "").strip()
    if fn and fn in fields_dict:
        return fields_dict[fn]
    if fn:
        fn_norm = fn.replace("\ufeff", "").strip()
        for k, v in fields_dict.items():
            if not isinstance(k, str):
                continue
            ks = k.replace("\ufeff", "").strip()
            if ks == fn or ks == fn_norm:
                return v
    return None


def extract_single_select_text(raw: Any) -> str:
    """从记录单元格解析展示文案。兼容飞书单选、文本、富文本等多种返回结构。"""
    if raw is None:
        return ""
    if isinstance(raw, str):
        return raw.strip()
    if isinstance(raw, list):
        parts: List[str] = []
        for item in raw:
            if isinstance(item, dict):
                t = item.get("text")
                if t is not None:
                    s = str(t).strip()
                    if s:
                        parts.append(s)
                    continue
                name = item.get("name")
                if name is not None:
                    s = str(name).strip()
                    if s:
                        parts.append(s)
            elif isinstance(item, str):
                s = item.strip()
                if s:
                    parts.append(s)
        if parts:
            return "\n".join(parts)
        return ""
    if isinstance(raw, dict):
        val = raw.get("value")
        if isinstance(val, str):
            return val.strip()
        if isinstance(val, list) and val:
            v0 = val[0]
            if isinstance(v0, dict):
                t = v0.get("text")
                if t is not None:
                    return str(t).strip()
                # 部分返回仅有 id，无 text
                name = v0.get("name")
                if name is not None:
                    return str(name).strip()
            if isinstance(v0, str):
                return v0.strip()
        t2 = raw.get("text")
        if t2 is not None:
            return str(t2).strip()
        name2 = raw.get("name")
        if name2 is not None:
            return str(name2).strip()
    return str(raw).strip()

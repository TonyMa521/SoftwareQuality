from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional

import requests

from infrastructure.feishu.feishu_tenant_token import FeishuTenantTokenCache

logger = logging.getLogger(__name__)


class FeishuWikiOpenApi:
    """飞书 Wiki v2：知识空间列表、空间下节点列表（分页）。"""

    def __init__(
        self,
        app_id: str,
        app_secret: str,
        base_url: str,
        timeout: int,
    ) -> None:
        self._base = base_url.rstrip("/")
        self._timeout = timeout
        self._token_cache = FeishuTenantTokenCache(
            app_id=app_id,
            app_secret=app_secret,
            base_url=base_url,
            timeout=timeout,
        )

    @property
    def token_cache(self) -> FeishuTenantTokenCache:
        """与 Bitable 等其它飞书接口共用同一租户令牌缓存。"""
        return self._token_cache

    def _headers(self) -> Dict[str, str]:
        return {"Authorization": f"Bearer {self._token_cache.get()}"}

    def _get_json(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        url = f"{self._base}{path}"
        t0 = time.perf_counter()
        resp = requests.get(
            url,
            headers=self._headers(),
            params=params or {},
            timeout=self._timeout,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000
        resp.raise_for_status()
        body = resp.json()
        code = body.get("code")
        if code != 0:
            logger.warning(
                "Feishu GET %s code=%s msg=%s elapsed_ms=%.0f",
                path,
                code,
                body.get("msg"),
                elapsed_ms,
            )
            raise RuntimeError(
                f"Feishu API 错误 path={path} code={code} msg={body.get('msg')}"
            )
        data = body.get("data")
        if not isinstance(data, dict):
            raise RuntimeError(f"Feishu API 响应缺少 data 对象 path={path}")
        logger.debug("Feishu GET %s ok elapsed_ms=%.0f", path, elapsed_ms)
        return data

    def _post_json(
        self,
        path: str,
        *,
        json_body: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        url = f"{self._base}{path}"
        t0 = time.perf_counter()
        resp = requests.post(
            url,
            headers={
                **self._headers(),
                "Content-Type": "application/json; charset=utf-8",
            },
            json=json_body if json_body is not None else {},
            timeout=self._timeout,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000
        if not resp.ok:
            snippet = (resp.text or "")[:800]
            logger.warning(
                "Feishu POST %s http=%s body=%s elapsed_ms=%.0f",
                path,
                resp.status_code,
                snippet,
                elapsed_ms,
            )
            raise RuntimeError(
                f"Feishu API HTTP {resp.status_code} path={path} body={snippet}"
            )
        body = resp.json()
        code = body.get("code")
        if code != 0:
            logger.warning(
                "Feishu POST %s code=%s msg=%s elapsed_ms=%.0f",
                path,
                code,
                body.get("msg"),
                elapsed_ms,
            )
            raise RuntimeError(
                f"Feishu API 错误 path={path} code={code} msg={body.get('msg')}"
            )
        data = body.get("data")
        if data is None:
            return {}
        if not isinstance(data, dict):
            raise RuntimeError(f"Feishu API 响应缺少 data 对象 path={path}")
        logger.debug("Feishu POST %s ok elapsed_ms=%.0f", path, elapsed_ms)
        return data

    def _delete_json(self, path: str) -> Dict[str, Any]:
        url = f"{self._base}{path}"
        t0 = time.perf_counter()
        resp = requests.delete(
            url,
            headers=self._headers(),
            timeout=self._timeout,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000
        if not resp.ok:
            snippet = (resp.text or "")[:800]
            logger.warning(
                "Feishu DELETE %s http=%s body=%s elapsed_ms=%.0f",
                path,
                resp.status_code,
                snippet,
                elapsed_ms,
            )
            raise RuntimeError(
                f"Feishu API HTTP {resp.status_code} path={path} body={snippet}"
            )
        body = resp.json()
        code = body.get("code")
        if code != 0:
            logger.warning(
                "Feishu DELETE %s code=%s msg=%s elapsed_ms=%.0f",
                path,
                code,
                body.get("msg"),
                elapsed_ms,
            )
            raise RuntimeError(
                f"Feishu API 错误 path={path} code={code} msg={body.get('msg')}"
            )
        data = body.get("data")
        if data is None:
            return {}
        if not isinstance(data, dict):
            raise RuntimeError(f"Feishu API 响应缺少 data 对象 path={path}")
        logger.debug("Feishu DELETE %s ok elapsed_ms=%.0f", path, elapsed_ms)
        return data

    def create_node(
        self,
        space_id: str,
        *,
        obj_type: str,
        parent_node_token: str,
        title: str,
        node_type: str = "origin",
    ) -> Dict[str, Any]:
        """在指定父节点下创建 Wiki 节点；返回 data.node。"""
        sid = str(space_id).strip()
        body: Dict[str, Any] = {
            "obj_type": (obj_type or "docx").strip(),
            "parent_node_token": (parent_node_token or "").strip(),
            "node_type": (node_type or "origin").strip(),
            "title": (title or "").strip(),
        }
        data = self._post_json(f"/open-apis/wiki/v2/spaces/{sid}/nodes", json_body=body)
        node = data.get("node")
        if not isinstance(node, dict):
            raise RuntimeError(f"Feishu wiki create_node 响应缺少 node: {data}")
        logger.info(
            "Feishu wiki create_node space=%s parent=%s title=%s node=%s",
            sid,
            body["parent_node_token"][:16],
            body["title"],
            (node.get("node_token") or "")[:16],
        )
        return node

    def copy_node(
        self,
        space_id: str,
        node_token: str,
        *,
        target_parent_token: str,
        title: str,
    ) -> Dict[str, Any]:
        """复制 Wiki 节点到目标父节点；返回 data.node。"""
        sid = str(space_id).strip()
        ntoken = str(node_token).strip()
        body: Dict[str, Any] = {
            "target_parent_token": (target_parent_token or "").strip(),
            "title": (title or "").strip(),
        }
        data = self._post_json(
            f"/open-apis/wiki/v2/spaces/{sid}/nodes/{ntoken}/copy",
            json_body=body,
        )
        node = data.get("node")
        if not isinstance(node, dict):
            raise RuntimeError(f"Feishu wiki copy_node 响应缺少 node: {data}")
        logger.info(
            "Feishu wiki copy_node src=%s parent=%s title=%s new=%s obj=%s",
            ntoken[:16],
            body["target_parent_token"][:16],
            body["title"],
            (node.get("node_token") or "")[:16],
            (node.get("obj_token") or "")[:16],
        )
        return node

    def delete_node(self, space_id: str, node_token: str) -> None:
        """删除 Wiki 节点。"""
        sid = str(space_id).strip()
        ntoken = str(node_token).strip()
        self._delete_json(f"/open-apis/wiki/v2/spaces/{sid}/nodes/{ntoken}")
        logger.info("Feishu wiki delete_node space=%s node=%s", sid, ntoken[:16])

    def list_spaces_page(
        self,
        *,
        page_size: int = 50,
        page_token: Optional[str] = None,
    ) -> Dict[str, Any]:
        """单页：返回 data（含 items、has_more、page_token）。"""
        params: Dict[str, Any] = {"page_size": min(50, max(1, page_size))}
        if page_token:
            params["page_token"] = page_token
        return self._get_json("/open-apis/wiki/v2/spaces", params)

    def list_all_spaces(self) -> List[Dict[str, Any]]:
        """聚合分页后的全部知识空间。"""
        out: List[Dict[str, Any]] = []
        page_token: Optional[str] = None
        while True:
            data = self.list_spaces_page(page_token=page_token)
            items = data.get("items") or []
            if isinstance(items, list):
                out.extend([x for x in items if isinstance(x, dict)])
            if not data.get("has_more"):
                break
            page_token = data.get("page_token")
            if not page_token:
                break
        logger.info("Feishu wiki list_all_spaces count=%s", len(out))
        return out

    def list_nodes_page(
        self,
        space_id: str,
        *,
        parent_node_token: Optional[str] = None,
        page_size: int = 50,
        page_token: Optional[str] = None,
    ) -> Dict[str, Any]:
        """单页子节点；根层不传 parent_node_token。"""
        sid = str(space_id).strip()
        params: Dict[str, Any] = {"page_size": min(50, max(1, page_size))}
        if parent_node_token:
            params["parent_node_token"] = parent_node_token
        if page_token:
            params["page_token"] = page_token
        path = f"/open-apis/wiki/v2/spaces/{sid}/nodes"
        return self._get_json(path, params)

    def list_all_nodes_under_parent(
        self,
        space_id: str,
        parent_node_token: Optional[str],
    ) -> List[Dict[str, Any]]:
        """某父节点下全部子节点（分页聚合）。parent 为 None 表示知识空间根下子节点。"""
        out: List[Dict[str, Any]] = []
        page_token: Optional[str] = None
        while True:
            data = self.list_nodes_page(
                space_id,
                parent_node_token=parent_node_token,
                page_token=page_token,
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
            "Feishu wiki list_all_nodes space_id=%s parent=%s count=%s",
            space_id,
            parent_node_token or "(root)",
            len(out),
        )
        return out

    def get_node(self, token: str) -> Dict[str, Any]:
        """按 node_token / wiki token 取节点详情（含 obj_token、obj_type、title）。"""
        tok = (token or "").strip()
        if not tok:
            raise ValueError("token 不能为空")
        data = self._get_json(
            "/open-apis/wiki/v2/spaces/get_node",
            params={"token": tok},
        )
        node = data.get("node")
        if not isinstance(node, dict):
            raise RuntimeError(f"Feishu wiki get_node 响应缺少 node: {data}")
        logger.info(
            "Feishu wiki get_node token=%s title=%s obj_type=%s",
            tok[:16],
            (node.get("title") or "")[:40],
            node.get("obj_type"),
        )
        return node

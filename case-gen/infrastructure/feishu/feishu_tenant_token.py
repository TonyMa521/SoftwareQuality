from __future__ import annotations

import logging
import threading
import time
from typing import Optional

import requests

logger = logging.getLogger(__name__)

# 提前刷新秒数，避免边界时刻 token 失效
_TOKEN_EXPIRE_MARGIN_SEC = 90


class FeishuTenantTokenCache:
    """tenant_access_token 进程内缓存，到期前刷新。"""

    def __init__(
        self,
        app_id: str,
        app_secret: str,
        base_url: str,
        timeout: int,
    ) -> None:
        self._app_id = app_id.strip()
        self._app_secret = app_secret.strip()
        self._base = base_url.rstrip("/")
        self._timeout = timeout
        self._lock = threading.Lock()
        self._token: Optional[str] = None
        self._expires_at: float = 0.0

    def get(self) -> str:
        with self._lock:
            now = time.time()
            if self._token and now < self._expires_at - _TOKEN_EXPIRE_MARGIN_SEC:
                return self._token
            url = f"{self._base}/open-apis/auth/v3/tenant_access_token/internal"
            logger.info("Feishu tenant token request app_id=%s", self._app_id)
            resp = requests.post(
                url,
                json={"app_id": self._app_id, "app_secret": self._app_secret},
                timeout=self._timeout,
            )
            resp.raise_for_status()
            body = resp.json()
            code = body.get("code")
            if code != 0:
                raise RuntimeError(
                    f"Feishu tenant_access_token 失败 code={code} msg={body.get('msg')}"
                )
            tok = body.get("tenant_access_token")
            if not tok or not isinstance(tok, str):
                raise RuntimeError("Feishu 响应缺少 tenant_access_token")
            expire_sec = int(body.get("expire") or 7200)
            self._token = tok
            self._expires_at = now + max(60, expire_sec)
            logger.info("Feishu tenant token ok expire_sec=%s", expire_sec)
            return self._token

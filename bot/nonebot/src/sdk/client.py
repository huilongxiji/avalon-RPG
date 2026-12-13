"""传输层：基址、令牌、玩家身份、防重复提交和统一的返回格式。"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote
from uuid import uuid4

import httpx
from pydantic import ValidationError

from ._contracts.game import BY_KEY
from .errors import ApiError, Unavailable
from .resources import Admin, Adventure, Bag, Catalog, Market, Props, Role, Shop

API_PREFIX = "/api/v1"
_PARAM = re.compile(r"{(\w+)}")


class AvalonClient:
    """一个后端连接，进程内共用。玩家相关的调用通过 :meth:`player` 取得。"""

    def __init__(self, base_url: str, token: str = "", *, timeout: float = 120,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._token = token
        self._timeout = timeout
        self._transport = transport
        self._http: httpx.AsyncClient | None = None

    def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            headers = {"Authorization": f"Bearer {self._token}"} if self._token else {}
            self._http = httpx.AsyncClient(base_url=self.base_url, headers=headers, timeout=self._timeout,
                                           transport=self._transport)
        return self._http

    async def close(self) -> None:
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    async def request(self, method: str, path: str, *, player_id: str | None = None, superuser: bool = False,
                      request_id: str | None = None, params: dict | None = None, json: Any = None) -> Any:
        """发一次请求，返回 data；后端拒绝时抛 ApiError，连不上时抛 Unavailable。"""
        headers = {"X-Actor-Superuser": str(superuser).lower()}
        if player_id:
            headers["X-Player-Openid"] = player_id
        if method != "GET":
            headers["Idempotency-Key"] = request_id or uuid4().hex
        try:
            resp = await self._client().request(method, path, headers=headers, params=params or None, json=json)
        except httpx.HTTPError as exc:
            raise Unavailable() from exc
        try:
            body = resp.json()
        except ValueError as exc:
            raise Unavailable("游戏服务返回了无法识别的内容") from exc
        if isinstance(body, dict) and body.get("ok") is False:
            err = body.get("error") or {}
            raise ApiError(err.get("code", "internal"), err.get("message"), **(err.get("detail") or {}))
        if resp.is_error:
            raise ApiError("invalid") if resp.status_code == 422 else Unavailable()
        return body.get("data") if isinstance(body, dict) and "ok" in body else body

    async def call(self, key: str, *, player_id: str | None = None, superuser: bool = False,
                   request_id: str | None = None, path: dict | None = None, body: dict | None = None,
                   query: dict | None = None) -> Any:
        """按接口名调用：路径参数、请求体校验和请求方式都来自接口表。"""
        op = BY_KEY[key]
        values = {"openid": player_id, **(path or {})}
        try:
            url = _PARAM.sub(lambda m: quote(str(values[m[1]]), safe=""), op.path)
        except KeyError as exc:
            raise ApiError("invalid", f"缺少参数 {exc.args[0]}") from None
        payload = None
        if op.body is not None:
            try:
                payload = op.body.model_validate(body or {}).model_dump(mode="json")
            except ValidationError as exc:
                raise ApiError("invalid", errors=exc.errors(include_url=False, include_context=False)) from None
        elif body:
            raise ApiError("invalid", f"接口 {key} 不接受请求体")
        return await self.request(op.method, API_PREFIX + url, player_id=player_id, superuser=superuser,
                                  request_id=request_id, params=query, json=payload)

    def player(self, player_id: str, *, superuser: bool = False, request_id: str | None = None) -> "Player":
        return Player(self, player_id, superuser=superuser, request_id=request_id)

    async def health(self) -> Any:
        """后端各服务和数据库的状态。"""
        return await self.request("GET", API_PREFIX + "/system/health")


class Player:
    """以某个玩家的身份调用后端；request_id 相同的写操作，后端只执行一次。"""

    def __init__(self, client: AvalonClient, player_id: str, *, superuser: bool = False,
                 request_id: str | None = None) -> None:
        self.client, self.player_id, self.superuser, self.request_id = client, player_id, superuser, request_id
        self.role, self.bag, self.props, self.shop = Role(self), Bag(self), Props(self), Shop(self)
        self.adventure, self.market, self.catalog, self.admin = Adventure(self), Market(self), Catalog(self), Admin(self)

    async def call(self, key: str, *, path: dict | None = None, body: dict | None = None,
                   query: dict | None = None, request_id: str | None = None) -> Any:
        return await self.client.call(key, player_id=self.player_id, superuser=self.superuser,
                                      request_id=request_id or self.request_id, path=path, body=body, query=query)

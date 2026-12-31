"""可信事件调用后端，以发送者身份构造 Bearer，处理重复提交及统一响应。"""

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

    def __init__(self, base_url: str, *, timeout: float = 120,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._transport = transport
        self._http: httpx.AsyncClient | None = None

    def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(base_url=self.base_url, timeout=self._timeout,
                                           transport=self._transport)
        return self._http

    async def close(self) -> None:
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    async def request(self, method: str, path: str, *, player_id: str | None = None,
                      request_id: str | None = None, params: dict | None = None, json: Any = None) -> Any:
        """发一次请求，返回 data；后端拒绝时抛 ApiError，连不上时抛 Unavailable。"""
        if not path.startswith("/") or path.startswith("//"):
            raise ApiError("invalid", "后端请求必须使用站内路径")
        if not player_id or player_id != player_id.strip() or not player_id.isprintable():
            raise ApiError("unauthorized", "事件缺少有效的玩家身份")
        headers = {"Authorization": f"Bearer {quote(player_id, safe='')}"}
        if method != "GET":
            headers["Idempotency-Key"] = request_id or uuid4().hex
        return await self._send(method, path, headers, params, json)

    @staticmethod
    def _bound_user(data: Any, openid: str, user_id: str | None) -> dict:
        user = data.get("user") if isinstance(data, dict) else None
        if not isinstance(user, dict) or user.get("role") not in ("admin", "user"):
            raise Unavailable("后端返回的账号信息不完整")
        if user.get("openid") != openid or (user_id is not None and user.get("user_id") not in (None, user_id)):
            raise ApiError("forbidden", "账号与当前玩家不匹配，请联系管理员。")
        return user

    async def register(self, openid: str, user_id: str) -> dict:
        """注册信息只取自已验证的 OneBot 发送者事件。"""
        data = await self.request("POST", "/api/v1/auth/register", player_id=openid,
                                  json={"openid": openid, "user_id": user_id})
        return self._bound_user(data, openid, user_id)

    async def me(self, openid: str, user_id: str | None = None) -> dict:
        data = await self.request("GET", "/api/v1/auth/me", player_id=openid)
        return self._bound_user(data, openid, user_id)

    async def _send(self, method: str, path: str, headers: dict, params: dict | None, json: Any) -> Any:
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

    async def call(self, key: str, *, player_id: str | None = None,
                   request_id: str | None = None, path: dict | None = None, body: dict | None = None,
                   query: dict | None = None) -> Any:
        """按接口名调用：路径参数、请求体校验和请求方式都来自接口表。"""
        op = BY_KEY[key]
        values = {"openid": player_id, **(path or {})}
        if not op.admin and values["openid"] != player_id:
            raise ApiError("forbidden", "只能操作自己的角色")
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
        return await self.request(op.method, API_PREFIX + url, player_id=player_id,
                                  request_id=request_id, params=query, json=payload)

    def player(self, player_id: str, *, request_id: str | None = None) -> "Player":
        return Player(self, player_id, request_id=request_id)

    async def health(self, player_id: str | None = None) -> Any:
        """后端各服务和数据库的状态。"""
        return await self.request("GET", API_PREFIX + "/system/health", player_id=player_id)


class Player:
    """以某个玩家的身份调用后端；request_id 相同的写操作，后端只执行一次。"""

    def __init__(self, client: AvalonClient, player_id: str, *,
                 request_id: str | None = None) -> None:
        self.client, self.player_id, self.request_id = client, player_id, request_id
        self.role, self.bag, self.props, self.shop = Role(self), Bag(self), Props(self), Shop(self)
        self.adventure, self.market, self.catalog, self.admin = Adventure(self), Market(self), Catalog(self), Admin(self)

    async def call(self, key: str, *, path: dict | None = None, body: dict | None = None,
                   query: dict | None = None, request_id: str | None = None) -> Any:
        return await self.client.call(key, player_id=self.player_id,
                                      request_id=request_id or self.request_id, path=path, body=body, query=query)

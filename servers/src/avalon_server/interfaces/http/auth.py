"""HTTP credential extraction; all identity policy belongs to IdentityService."""

from __future__ import annotations

from ipaddress import ip_address
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette.requests import HTTPConnection

from avalon_contracts.errors import GameError
from avalon_server.application.context import RequestContext
from avalon_server.domains.identity.repository import Principal, User

bearer = HTTPBearer(scheme_name="Account", auto_error=False, description="可信发言人编号或管理员登录的 Authorization 响应头")


def container(connection: HTTPConnection):
    return connection.app.state.container


def client_ip(connection: HTTPConnection) -> str:
    return connection.client.host[:64] if connection.client else ""


def trusted_event_source(connection: HTTPConnection) -> bool:
    """Only directly connected, explicitly trusted senders can assert event identities."""
    if any(k in connection.headers for k in ("origin", "sec-fetch-site", "forwarded", "via",
                                              "x-forwarded-for", "x-forwarded-host", "x-real-ip")):
        return False
    try:
        peer = str(ip_address(client_ip(connection)))
    except ValueError:
        return False
    return peer in container(connection).settings.identity_sources


def _origin_allowed(origin: str, host: str | None, cors_origins: tuple[str, ...]) -> bool:
    try:
        parsed = urlsplit(origin)
    except ValueError:
        return False
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return False
    if parsed.netloc == host:
        return True
    normalized = f"{parsed.scheme}://{parsed.netloc}"
    return "*" in cors_origins or normalized in cors_origins


def check_origin(connection: HTTPConnection) -> None:
    cors_origins = container(connection).settings.cors_origins
    origin = connection.headers.get("origin")
    if connection.headers.get("sec-fetch-site") == "cross-site":
        if not origin or not _origin_allowed(origin, connection.headers.get("host"), cors_origins):
            raise GameError("forbidden", "不允许未授权的跨站请求")
    if origin and not _origin_allowed(origin, connection.headers.get("host"), cors_origins):
        raise GameError("forbidden", "请求来源不正确，请检查后端 AVALON_CORS_ORIGINS 配置或从同源访问")


def authorization(connection: HTTPConnection) -> str:
    values = connection.headers.getlist("authorization")
    if len(values) != 1:
        raise GameError("unauthorized", "需要唯一的 Bearer 凭据")
    return values[0]


async def principal(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Principal:
    if credentials is None:
        raise GameError("unauthorized", "请提供 Bearer 身份")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        check_origin(request)
    return await container(request).identity.authenticate(
        authorization(request), trusted=trusted_event_source(request)
    )


async def current_user(caller: Annotated[Principal, Depends(principal)]) -> User:
    return caller.user


async def admin_user(user: Annotated[User, Depends(current_user)]) -> User:
    if user.role != "admin":
        raise GameError("forbidden", "仅管理员可以执行此操作")
    return user


async def admin_actor(user: Annotated[User, Depends(admin_user)]) -> str:
    return user.username


async def player_actor(request: Request, caller: Annotated[Principal, Depends(principal)]) -> None:
    """The verified account owns the player identity. An admin action may explicitly target other players."""
    if not caller.subject and caller.role != "admin":
        raise GameError("forbidden", "请先注册并绑定玩家身份")
    container(request).identity.player_limiter.check(caller.owner)
    request.state.player_actor = RequestContext(
        subject=caller.subject, role=caller.role, ip=client_ip(request)
    )
    request.state.account_owner = caller.owner

"""HTTP credential extraction; all identity policy belongs to IdentityService."""

from __future__ import annotations

import hmac
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, Request
from starlette.requests import HTTPConnection

from avalon_contracts.errors import GameError
from avalon_server.domains.identity.repository import ServiceIdentity, User
from avalon_server.domains.identity.service import COOKIE_NAME, csrf_token

SESSION_HEADER = "x-avalon-session"


def container(connection: HTTPConnection):
    return connection.app.state.container


def client_ip(connection: HTTPConnection) -> str:
    return connection.client.host[:64] if connection.client else ""


def session_token(connection: HTTPConnection) -> str:
    cookie = connection.cookies.get(COOKIE_NAME, "").strip()
    if cookie:
        return cookie
    return connection.headers.get(SESSION_HEADER, "").strip()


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


async def current_user(request: Request) -> User:
    token = session_token(request)
    user = await container(request).identity.session(token)
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        check_origin(request)
        supplied = request.headers.get("x-csrf-token", "")
        if not hmac.compare_digest(supplied.encode(), csrf_token(token).encode()):
            raise GameError("forbidden", "页面校验已失效，请刷新后重试")
    return user


def require_role(role: str):
    async def dependency(request: Request, user: Annotated[User, Depends(current_user)]) -> User:
        container(request).identity.require_role(user, role)
        return user

    return dependency


async def editor_actor(user: Annotated[User, Depends(require_role("editor"))]) -> str:
    return user.username


async def admin_actor(user: Annotated[User, Depends(require_role("admin"))]) -> str:
    return user.username


def require_scope(scope: str):
    async def dependency(request: Request) -> ServiceIdentity:
        return await container(request).identity.service(
            request.headers.get("authorization", ""), scope
        )

    return dependency


async def player_actor(request: Request):
    actor = await container(request).identity.player(
        request.headers.get("authorization", ""),
        request.headers.get("x-player-openid", ""),
        request.headers.get("x-actor-superuser", "false"),
        client_ip(request),
    )
    request.state.player_actor = actor
    return actor


async def health_access(request: Request):
    if session_token(request):
        return await current_user(request)
    identity = await container(request).identity.service(request.headers.get("authorization", ""))
    if not {"sim", "player"}.intersection(identity.scopes):
        raise GameError("forbidden")
    return identity

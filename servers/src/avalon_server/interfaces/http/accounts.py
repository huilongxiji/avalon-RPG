"""Website login and administration transport. No public account creation endpoint."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator

from avalon_contracts.common import ApiResponse
from avalon_contracts.errors import GameError
from avalon_server.domains.identity.passwords import validate_password
from avalon_server.domains.identity.repository import User
from avalon_server.domains.identity.service import COOKIE_NAME, SESSION_SECONDS, csrf_token

from .auth import check_origin, client_ip, container, current_user, require_role, session_token

router = APIRouter(prefix="/api/v1", tags=["网站账号"])
Username = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
Role = Literal["viewer", "editor", "admin", "super"]
CurrentUser = Annotated[User, Depends(current_user)]
SuperUser = Annotated[User, Depends(require_role("super"))]


class LoginBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: Username
    password: SecretStr = Field(min_length=1, max_length=128)


class NewPassword(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: SecretStr = Field(min_length=12, max_length=128)

    @field_validator("password")
    @classmethod
    def valid_password(cls, value: SecretStr) -> SecretStr:
        validate_password(value.get_secret_value())
        return value


class ChangePassword(NewPassword):
    current_password: SecretStr = Field(min_length=1, max_length=128)


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Role
    disabled: bool


@router.post("/auth/login")
async def login(body: LoginBody, request: Request, response: Response):
    check_origin(request)
    if request.headers.get("x-avalon-client") != "web":
        raise GameError("forbidden", "请从网站登录页面提交")
    identity = container(request).identity
    data, token = await identity.login(
        body.username,
        body.password.get_secret_value(),
        session_token(request),
        client_ip(request),
    )
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=SESSION_SECONDS,
        httponly=True,
        secure=identity.web_cookie_secure or request.url.scheme == "https",
        samesite="lax",
        path="/",
    )
    if request.headers.get("x-avalon-session-mode") == "token":
        data = {**data, "session_token": token}
    return ApiResponse.success(data)


@router.get("/auth/me")
async def me(request: Request, user: CurrentUser):
    token = session_token(request)
    return ApiResponse.success({"user": user.public(), "csrf_token": csrf_token(token)})


@router.post("/auth/logout")
async def logout(request: Request, response: Response, user: CurrentUser):
    await container(request).identity.logout(user, session_token(request), client_ip(request))
    response.delete_cookie(COOKIE_NAME, path="/")
    return ApiResponse.success(None)


@router.put("/auth/password")
async def change_password(body: ChangePassword, request: Request, response: Response, user: CurrentUser):
    await container(request).identity.change_password(
        user,
        body.current_password.get_secret_value(),
        body.password.get_secret_value(),
        client_ip(request),
    )
    response.delete_cookie(COOKIE_NAME, path="/")
    return ApiResponse.success(None)


@router.get("/admin/users")
async def users(
    request: Request,
    actor: SuperUser,
    q: str = Query(default="", max_length=64),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    role: Role | None = None,
    disabled: bool | None = None,
):
    return ApiResponse.success(
        await container(request).identity.users(actor, q, page, size, role, disabled)
    )


@router.patch("/admin/users/{user_id}")
async def update_user(user_id: int, body: UserUpdate, request: Request, actor: SuperUser):
    return ApiResponse.success(
        await container(request).identity.update_user(
            actor, user_id, body.role, body.disabled, client_ip(request)
        )
    )


@router.put("/admin/users/{user_id}/password")
async def reset_password(user_id: int, body: NewPassword, request: Request, actor: SuperUser):
    await container(request).identity.reset_password(
        actor, user_id, body.password.get_secret_value(), client_ip(request)
    )
    return ApiResponse.success(None)

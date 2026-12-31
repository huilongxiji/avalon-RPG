"""Personal registration, administrator login and account management."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator

from avalon_contracts.common import ApiResponse, Page
from avalon_contracts.errors import GameError
from avalon_server.domains.identity.passwords import validate_password
from avalon_server.domains.identity.repository import User

from . import tags
from .auth import (
    admin_user,
    authorization,
    bearer,
    check_origin,
    client_ip,
    container,
    current_user,
    trusted_event_source,
)

router = APIRouter(prefix="/api/v1")
Username = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
Role = Literal["user", "admin"]
CurrentUser = Annotated[User, Depends(current_user)]
AdminUser = Annotated[User, Depends(admin_user)]


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    openid: str = Field(min_length=1, max_length=64, description="NB 当前发言者 user_openid，缺少时使用 user_id")
    user_id: str | None = Field(default=None, min_length=1, max_length=64, description="事件提供的平台账号")


class PlayerRole(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Role


class AccountView(BaseModel):
    id: int
    username: str
    role: Role
    openid: str | None = Field(description="绑定的玩家编号，尚未绑定时为 null")
    user_id: str | None = Field(description="可信来源登记的平台账号，不读取玩家自行编辑的资料")
    disabled: bool
    created_at: str
    last_login_at: str | None


class IdentityView(BaseModel):
    user: AccountView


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


@router.post("/auth/register", tags=[tags.DATA], summary="登记当前发言者", dependencies=[Depends(bearer)],
             response_model=ApiResponse[IdentityView])
async def register_player(body: Registration, request: Request):
    check_origin(request)
    if not trusted_event_source(request):
        raise GameError("forbidden", "仅可信身份来源可登记玩家")
    identity = container(request).identity
    if identity.event_id(authorization(request)) != body.openid:
        raise GameError("forbidden", "玩家编号与发言者不一致")
    return ApiResponse.success(await identity.register_player(body.openid, body.user_id, client_ip(request)))


@router.post("/auth/login", tags=[tags.DATA], summary="管理员登录", response_model=ApiResponse[IdentityView],
             responses={200: {"headers": {"Authorization": {"description": "登录后原样用于后续请求，有效期 8 小时",
                                                           "schema": {"type": "string"}}}}})
async def login(body: LoginBody, request: Request, response: Response):
    check_origin(request)
    data, session = await container(request).identity.login(
        body.username, body.password.get_secret_value(), client_ip(request)
    )
    response.headers["Authorization"] = f"Bearer {session}"
    return ApiResponse.success(data)


@router.get("/auth/me", tags=[tags.DATA], summary="查询当前账号与绑定玩家", response_model=ApiResponse[IdentityView])
async def me(user: CurrentUser):
    return ApiResponse.success({"user": user.public()})


@router.post("/auth/logout", tags=[tags.DATA], summary="退出当前登录", response_model=ApiResponse[None])
async def logout(request: Request, user: CurrentUser):
    await container(request).identity.logout(user, authorization(request).partition(" ")[2], client_ip(request))
    return ApiResponse.success(None)


@router.put("/auth/password", tags=[tags.DATA], summary="修改本人管理员密码", response_model=ApiResponse[None])
async def change_password(body: ChangePassword, request: Request, user: AdminUser):
    await container(request).identity.change_password(
        user, body.current_password.get_secret_value(), body.password.get_secret_value(), client_ip(request)
    )
    return ApiResponse.success(None)


@router.get("/admin/users", tags=[tags.ADMIN], summary="查询账号列表", response_model=ApiResponse[Page[AccountView]])
async def users(
    request: Request,
    actor: AdminUser,
    q: str = Query(default="", max_length=64, description="按账号名、玩家编号或平台账号模糊匹配"),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    role: Role | None = None,
    disabled: bool | None = None,
):
    return ApiResponse.success(
        await container(request).identity.users(actor, q, page, size, role, disabled)
    )


@router.patch("/admin/users/by-player/{player_id}/role", tags=[tags.ADMIN],
              summary="按 user_openid 或 user_id 设置权限", response_model=ApiResponse[AccountView])
async def set_player_role(player_id: str, body: PlayerRole, request: Request, actor: AdminUser):
    identity = container(request).identity
    return ApiResponse.success(await identity.set_player_role(player_id, body.role, actor, client_ip(request)))


@router.patch("/admin/users/{user_id}", tags=[tags.ADMIN], summary="调整角色与启用状态", response_model=ApiResponse[AccountView])
async def update_user(user_id: int, body: UserUpdate, request: Request, actor: AdminUser):
    return ApiResponse.success(
        await container(request).identity.update_user(
            actor, user_id, body.role, body.disabled, client_ip(request)
        )
    )


@router.put("/admin/users/{user_id}/password", tags=[tags.ADMIN], summary="重置其他账号密码", response_model=ApiResponse[None])
async def reset_password(user_id: int, body: NewPassword, request: Request, actor: AdminUser):
    await container(request).identity.reset_password(
        actor, user_id, body.password.get_secret_value(), client_ip(request)
    )
    return ApiResponse.success(None)

"""网站「定制宝石」管理：列表、创建、修改、发放到玩家背包、删除。需要管理员权限。"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from avalon_contracts.common import ApiResponse
from avalon_contracts.errors import GameError
from avalon_server.domains.players.policies import FEATURE_LABEL

from .auth import admin_actor, container

router = APIRouter(prefix="/api/v1/sponsor/gems", tags=["定制宝石"])
Admin = Annotated[str, Depends(admin_actor)]
GemName = Annotated[str, Path(min_length=1, max_length=128)]
Feature = Literal["pity", "stamina", "boss", "drop_pct", "coin_pct", "exp_pct", "bless", "chain", "explore"]


class GemWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    features: list[Feature] = Field(min_length=1)


class GemCreate(GemWrite):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class GemGrant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]


def _flags(features: list[str]) -> dict[str, bool]:
    return {key: key in features for key in FEATURE_LABEL}


def _sponsor(request: Request):
    return container(request).game_services.sponsor


@router.get("")
async def list_gems(request: Request, actor: Admin):
    return ApiResponse.success({"gems": await _sponsor(request).list_gems(), "features": FEATURE_LABEL})


@router.post("")
async def create_gem(body: GemCreate, request: Request, actor: Admin):
    return ApiResponse.success(await _sponsor(request).create_gem(body.name, _flags(body.features), actor=actor))


@router.put("/{name}")
async def update_gem(name: GemName, body: GemWrite, request: Request, actor: Admin):
    return ApiResponse.success(await _sponsor(request).update_gem(name, _flags(body.features)))


@router.post("/{name}/grant")
async def grant_gem(name: GemName, body: GemGrant, request: Request, actor: Admin):
    """target 可以填玩家 openid 或登记过的 QQ 号。"""
    players = container(request).game_services.players
    openid = body.target
    if not await players.user_exists(openid):
        openid = await players.openid_by_user_id(body.target) or ""
    if not openid:
        raise GameError("no_user", "找不到这个玩家（填 openid 或登记过的 QQ 号）")
    return ApiResponse.success(await _sponsor(request).grant_gem(name, openid))


@router.delete("/{name}")
async def delete_gem(name: GemName, request: Request, actor: Admin):
    (ok, error, text) = await _sponsor(request).remove_named_gem(name)
    if not ok:
        raise GameError(error or "invalid")
    return ApiResponse.success({"text": text})

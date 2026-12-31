"""Authenticated resource routes dispatch directly to the game application object."""

from __future__ import annotations

import inspect
import re
from dataclasses import replace
from typing import Any

from fastapi import APIRouter, Body, Depends, Path, Request

from avalon_contracts.api.game import OPERATIONS, Operation
from avalon_contracts.api.game_views import RESPONSES
from avalon_contracts.common import ApiResponse
from avalon_contracts.errors import GameError

from . import tags
from .auth import container, player_actor

router = APIRouter(prefix="/api/v1", dependencies=[Depends(player_actor)])

# The game dispatcher reads these flags from request.query_params, separately from path values.
MARKET_QUERY = {
    "parameters": [
        {
            "name": name,
            "in": "query",
            "required": False,
            "schema": {"type": "boolean", "default": False},
            "description": description,
        }
        for name, description in (
            ("mine", "传 true 仅列出本人寄售的装备，包括暂停出售的挂单。"),
            ("with_rules", "传 true 返回 items 和交易规则 rules，省略时直接返回挂单数组。"),
        )
    ]
}


def endpoint(operation: Operation):
    async def handle(request: Request, **values: Any):
        actor = request.state.player_actor
        if operation.admin and not actor.superuser:
            raise GameError("forbidden")
        if not actor.subject:
            if not operation.admin:
                raise GameError("forbidden", "请先绑定自己的玩家身份")
            actor = replace(actor, subject=request.state.account_owner)
        owner = values.get("openid", actor.subject)
        if owner != actor.subject and not operation.admin:
            raise GameError("forbidden", "只能操作自己的角色")
        request_id = request.headers.get("Idempotency-Key", "").strip()
        if request_id and not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", request_id):
            raise GameError("invalid", "请求编号格式不正确")
        context = replace(actor, request_id=request_id)
        body = values.pop('body', None)
        data = await container(request).game.execute(operation, context, values, dict(request.query_params), body)
        return ApiResponse.success(data)

    # 显式签名让每条资源路由生成准确的请求体/路径参数 OpenAPI，而非不透明 RPC。
    parameters = [inspect.Parameter("request", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=Request)]
    for name in re.findall(r"\{(\w+)\}", operation.path):
        annotation = int if name in ("id", "index", "group_id") else str
        parameters.append(inspect.Parameter(name, inspect.Parameter.KEYWORD_ONLY, annotation=annotation,
                                            default=Path(..., ge=0 if operation.key == "item" else 1) if annotation is int else Path(..., min_length=1, max_length=128)))
    if operation.body:
        parameters.append(inspect.Parameter("body", inspect.Parameter.KEYWORD_ONLY, annotation=operation.body, default=Body(...)))
    handle.__signature__ = inspect.Signature(parameters)
    handle.__name__ = operation.key
    return handle


for operation in OPERATIONS:
    router.add_api_route(operation.path, endpoint(operation), methods=[operation.method], summary=operation.title,
                         tags=[tags.ADMIN if operation.admin else tags.DATA],
                         openapi_extra=MARKET_QUERY if operation.key == "market" else None,
                         operation_id="game_" + operation.key, response_model=ApiResponse[RESPONSES[operation.key]])

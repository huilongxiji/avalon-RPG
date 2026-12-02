"""Authenticated resource routes dispatch directly to the game application object."""

from __future__ import annotations

import inspect
import re
import uuid
from dataclasses import replace
from typing import Any

from fastapi import APIRouter, Body, Depends, Path, Request

from avalon_contracts.api.game import OPERATIONS, Operation
from avalon_contracts.api.game_views import RESPONSES
from avalon_contracts.common import ApiResponse
from avalon_contracts.errors import GameError

from .auth import container, player_actor

router = APIRouter(prefix="/api/v1", tags=["玩家"], dependencies=[Depends(player_actor)])


def endpoint(operation: Operation):
    async def handle(request: Request, **values: Any):
        actor = request.state.player_actor
        if operation.admin and not actor.superuser:
            raise GameError("forbidden")
        owner = values.get("openid", actor.subject)
        if owner != actor.subject and not operation.admin:
            raise GameError("forbidden", "只能操作自己的角色")
        request_id = request.headers.get("Idempotency-Key", "") or str(uuid.uuid4())
        if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", request_id):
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
                         operation_id="game_" + operation.key, response_model=ApiResponse[RESPONSES[operation.key]])

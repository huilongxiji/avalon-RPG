"""管理员下载规则模板并以工作簿原始二进制内容预检或批量新增。"""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel

from avalon_contracts.common import ApiResponse
from avalon_contracts.errors import GameError
from avalon_server.domains.rules import excel

from . import tags
from .auth import admin_actor, admin_user, container

MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
router = APIRouter(prefix="/api/v1/rules/excel", dependencies=[Depends(admin_user)])
BINARY = {MIME: {"schema": {"type": "string", "format": "binary"}}}


class ImportRecord(BaseModel):
    row: int
    key: int | str | None
    name: str
    kind: str
    value: int


class ImportResult(BaseModel):
    applied: bool
    records: list[ImportRecord]


@router.get(
    "/{category}/template",
    tags=[tags.DATA],
    summary="下载装备或怪物导入模板",
    response_class=Response,
    responses={200: {"content": BINARY}},
)
async def template(category: excel.Category):
    content = await asyncio.to_thread(excel.template, category)
    return Response(
        content,
        media_type=MIME,
        headers={"Content-Disposition": f'attachment; filename="avalon-{category}.xlsx"'},
    )


@router.post(
    "/{category}",
    tags=[tags.DATA],
    summary="预检或新增 Excel 装备、怪物",
    openapi_extra={"requestBody": {"required": True, "content": BINARY}},
    response_model=ApiResponse[ImportResult],
)
async def upload(
    category: excel.Category,
    request: Request,
    actor: Annotated[str, Depends(admin_actor)],
    apply: bool = False,
):
    """请求体为 .xlsx 文件，默认预检。确认后用相同文件和 apply=true 再次提交。"""
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > excel.MAX_BYTES:
            raise GameError("invalid", "工作簿不能超过 2 MiB")
        raw.extend(chunk)
    rows = await asyncio.to_thread(excel.read_rows, bytes(raw))
    return ApiResponse.success(
        await excel.import_rows(
            container(request).rule_editor, category, rows, actor=actor, apply=apply
        )
    )

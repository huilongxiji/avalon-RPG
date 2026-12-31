"""Authenticated health details for this backend instance."""
import os
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request

from avalon_contracts.api.system import ServiceState
from avalon_contracts.common import ApiResponse

from . import tags
from .auth import admin_user, container, principal

router = APIRouter(prefix='/api/v1/system', tags=[tags.HEALTH])


@router.get('/health', dependencies=[Depends(principal)])
async def health(request: Request):
    return ApiResponse.success(await container(request).health())


@router.get('/services', response_model=ApiResponse[list[ServiceState]], dependencies=[Depends(admin_user)])
async def services(request: Request):
    state = await container(request).health()
    ok = state['ok']
    return ApiResponse.success([ServiceState(key='backend', name='后端 API',
            status='running' if ok else 'unhealthy', pid=os.getpid(),
            last_ok=datetime.now(timezone.utc) if ok else None,
            message='服务与数据库正常' if ok else '后端尚未就绪或数据库检查失败')])

"""Authenticated health details for this backend instance."""
import os
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request

from avalon_contracts.api.system import ServiceState
from avalon_contracts.common import ApiResponse

from .auth import container, current_user, health_access

router = APIRouter(prefix='/api/v1/system', tags=['系统'])


@router.get('/health', dependencies=[Depends(health_access)])
async def health(request: Request):
    return ApiResponse.success(await container(request).health())


@router.get('/services', response_model=ApiResponse[list[ServiceState]], dependencies=[Depends(current_user)])
async def services(request: Request):
    state = await container(request).health()
    ok = state['ok']
    return ApiResponse.success([ServiceState(key='backend', name='后端 API',
            status='running' if ok else 'unhealthy', pid=os.getpid(),
            last_ok=datetime.now(timezone.utc) if ok else None,
            message='服务与数据库正常' if ok else '后端尚未就绪或数据库检查失败')])

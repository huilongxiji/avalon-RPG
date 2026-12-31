"""Authenticated website access to the statistics read model."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from avalon_contracts.api.stats import StatsFilter, StatsKind
from avalon_contracts.common import ApiResponse

from . import tags
from .auth import admin_user, container

router = APIRouter(prefix='/api/v1/stats', tags=[tags.DATA], dependencies=[Depends(admin_user)])


@router.get('/{kind}', response_model=ApiResponse[dict])
async def statistics(kind: StatsKind, request: Request, filters: Annotated[StatsFilter, Query()]):
    return ApiResponse.success(await container(request).statistics.query(kind, filters))

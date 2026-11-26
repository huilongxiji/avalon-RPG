"""Simulation routes never access player state; task owners come from verified credentials."""
from typing import Annotated

from avalon_contracts.api.sim import (
    SimBattleRequest,
    SimCompareRequest,
    SimJobRequest,
    SimStatsRequest,
)
from avalon_contracts.common import ApiResponse
from fastapi import APIRouter, Depends, Query, Request

from avalon_server.domains.identity.repository import ServiceIdentity

from .auth import container, require_scope

router = APIRouter(prefix='/api/v1/sim', tags=['模拟'], dependencies=[Depends(require_scope('sim'))])
Caller = Annotated[ServiceIdentity, Depends(require_scope('sim'))]


@router.get('/catalog')
async def catalog(request: Request, rules: str = 'active'):
    return ApiResponse.success(await container(request).simulation.catalog(rules))


@router.get('/desktop/catalog')
async def desktop_catalog(request: Request):
    return ApiResponse.success(await container(request).simulation.desktop_catalog())


@router.post('/stats')
async def stats(body: SimStatsRequest, request: Request):
    return ApiResponse.success(await container(request).simulation.stats(body))


@router.post('/battle')
async def battle(body: SimBattleRequest, request: Request, caller: Caller):
    return ApiResponse.success(await container(request).simulation.battle(body, str(caller.id)))


@router.post('/jobs')
async def create_job(body: SimJobRequest, request: Request, caller: Caller):
    return ApiResponse.success(await container(request).simulation.submit(body, str(caller.id)))


@router.get('/jobs')
async def list_jobs(request: Request, caller: Caller, limit: int = Query(default=50, ge=1, le=200)):
    return ApiResponse.success(container(request).simulation.list(str(caller.id), limit))


@router.get('/jobs/{job_id}')
async def get_job(job_id: int, request: Request, caller: Caller):
    return ApiResponse.success(container(request).simulation.get(job_id, str(caller.id)))


@router.delete('/jobs/{job_id}')
async def cancel_job(job_id: int, request: Request, caller: Caller):
    return ApiResponse.success(container(request).simulation.cancel(job_id, str(caller.id)))


@router.get('/jobs/{job_id}/report')
async def report(job_id: int, request: Request, caller: Caller):
    return ApiResponse.success(container(request).simulation.report(job_id, str(caller.id)))


@router.get('/jobs/{job_id}/samples')
async def samples(job_id: int, request: Request, caller: Caller):
    return ApiResponse.success(container(request).simulation.report(job_id, str(caller.id))['samples'])


@router.post('/compare')
async def compare(body: SimCompareRequest, request: Request, caller: Caller):
    return ApiResponse.success(container(request).simulation.compare(body, str(caller.id)))


@router.get('/presets')
async def presets(request: Request):
    return ApiResponse.success(container(request).simulation.presets())

"""Simulation routes never access player state; task owners come from verified credentials."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from avalon_contracts.api.sim import (
    SimBattleRequest,
    SimCompareRequest,
    SimJobRequest,
    SimStatsRequest,
)
from avalon_contracts.common import ApiResponse
from avalon_server.domains.identity.repository import Principal

from . import tags
from .auth import container, principal

router = APIRouter(prefix='/api/v1/sim', tags=[tags.COMPUTE], dependencies=[Depends(principal)])
Caller = Annotated[Principal, Depends(principal)]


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
    return ApiResponse.success(await container(request).simulation.battle(body, caller.owner))


@router.post('/jobs')
async def create_job(body: SimJobRequest, request: Request, caller: Caller):
    return ApiResponse.success(await container(request).simulation.submit(body, caller.owner))


@router.get('/jobs')
async def list_jobs(request: Request, caller: Caller, limit: int = Query(default=50, ge=1, le=200)):
    return ApiResponse.success(container(request).simulation.list(caller.owner, limit))


@router.get('/jobs/{job_id}')
async def get_job(job_id: int, request: Request, caller: Caller):
    return ApiResponse.success(container(request).simulation.get(job_id, caller.owner))


@router.delete('/jobs/{job_id}')
async def cancel_job(job_id: int, request: Request, caller: Caller):
    return ApiResponse.success(container(request).simulation.cancel(job_id, caller.owner))


@router.get('/jobs/{job_id}/report')
async def report(job_id: int, request: Request, caller: Caller):
    return ApiResponse.success(container(request).simulation.report(job_id, caller.owner))


@router.get('/jobs/{job_id}/samples')
async def samples(job_id: int, request: Request, caller: Caller):
    return ApiResponse.success(container(request).simulation.report(job_id, caller.owner)['samples'])


@router.post('/compare')
async def compare(body: SimCompareRequest, request: Request, caller: Caller):
    return ApiResponse.success(container(request).simulation.compare(body, caller.owner))


@router.get('/presets')
async def presets(request: Request):
    return ApiResponse.success(container(request).simulation.presets())

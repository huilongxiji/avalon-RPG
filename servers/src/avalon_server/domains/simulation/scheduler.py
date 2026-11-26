"""Bounded admission, task ownership, and cancellation for simulation jobs."""

from __future__ import annotations

import asyncio
import secrets
import time

from avalon_contracts.api.sim import SimJobInfo, SimJobRequest
from avalon_contracts.errors import GameError

from . import compute
from .repository import TERMINAL
from .snapshot import DATA


class SimulationScheduler:
    def __init__(self, repository, executor, *, workers=2, capacity=32):
        if workers < 1 or capacity < workers:
            raise ValueError("Invalid simulation capacity")
        self.repository, self.executor = repository, executor
        self.workers, self.capacity = workers, capacity
        self._runner = None
        self._running = {}
        self._stopping = True

    @property
    def running(self):
        return self._runner is not None and not self._runner.done() and not self._stopping

    def start(self):
        if self._runner is None:
            self.repository.open()
            self._stopping = False
            self._runner = asyncio.create_task(self._schedule(), name="simulation-queue")

    async def stop(self):
        self._stopping = True
        if self._runner is not None:
            self._runner.cancel()
            await asyncio.gather(self._runner, return_exceptions=True)
            self._runner = None
        for task in list(self._running.values()):
            task.cancel()
        await asyncio.gather(*list(self._running.values()), return_exceptions=True)
        self._running.clear()
        if self.repository.db is not None:
            self.repository.fail_unfinished("服务已停止，请重新提交任务")
            self.repository.close()

    def submit(self, owner, body: SimJobRequest, version, digest, snapshot):
        if self._stopping:
            raise GameError("unavailable", "模拟队列正在停止")
        if not owner:
            raise GameError("forbidden", "模拟任务必须属于已鉴权的身份")
        if self.repository.pending_count() >= self.capacity:
            raise GameError("rate_limited", "模拟队列已满，请稍后重试")
        if body.type == "world_boss" and not body.targets:
            body = body.model_copy(update={"targets": ["world_boss"]})
        compute.validate(DATA.validate_python(snapshot).compile(version), body)
        body = body.model_copy(
            update={"seed": body.seed if body.seed is not None else secrets.randbits(48)}
        )
        info = SimJobInfo(
            id=0,
            type=body.type,
            status="queued",
            name=body.name,
            rules_version=version,
            rules_digest=digest,
            seed=body.seed,
            total=body.runs * len(body.loadouts) * len(body.targets),
        )
        return self.repository.create(owner, body, info, snapshot)

    def cancel(self, job_id, owner):
        info = self.repository.get(job_id, owner)
        if info.status not in TERMINAL:
            info.status, info.message = "cancelled", "任务已取消"
            self.repository.save(info)
            if task := self._running.get(job_id):
                task.cancel()
        return info

    async def wait(self, job_id, owner, seconds=20):
        deadline = time.monotonic() + seconds
        while True:
            info = self.repository.get(job_id, owner)
            if info.status in TERMINAL or time.monotonic() >= deadline:
                return info
            await asyncio.sleep(0.05)

    async def _schedule(self):
        while not self._stopping:
            self._running = {key: task for key, task in self._running.items() if not task.done()}
            free = self.workers - len(self._running)
            if free > 0:
                for job_id in self.repository.queued(free):
                    info = self.repository.get(job_id)
                    info.status = "running"
                    self.repository.save(info)
                    self._running[job_id] = asyncio.create_task(self.executor.execute(job_id))
            await asyncio.sleep(0.05)

"""Simulation use cases connecting frozen rules with the isolated job scheduler."""

from avalon_contracts.api.sim import SimJobRequest

from . import compute, desktop
from .snapshot import DATA


class SimulationService:
    def __init__(self, snapshots, scheduler):
        self.snapshots, self.scheduler = snapshots, scheduler

    async def catalog(self, rules="active"):
        version, digest, snapshot = await self.snapshots.capture(rules)
        return {
            "rules_version": version,
            "rules_digest": digest,
            **snapshot,
            "supported_jobs": compute.SUPPORTED,
        }

    async def desktop_catalog(self):
        return desktop.build(*await self.snapshots.capture("active"))

    async def stats(self, body):
        version, digest, snapshot = await self.snapshots.capture(body.rules)
        return {
            **compute.stats(DATA.validate_python(snapshot).compile(version), body.loadout),
            "rules_digest": digest,
        }

    async def submit(self, body, owner):
        version, digest, snapshot = await self.snapshots.capture(body.rules)
        return self.scheduler.submit(owner, body, version, digest, snapshot)

    async def battle(self, body, owner):
        request = SimJobRequest(
            type="world_boss" if body.target == "world_boss" else "batch",
            rules=body.rules,
            loadouts=[body.loadout],
            targets=[body.target],
            runs=body.runs,
            seed=body.seed,
            params=body.params,
        )
        job = await self.submit(request, owner)
        if body.runs <= 200:
            job = await self.scheduler.wait(job.id, owner)
        return {
            "job": job.model_dump(),
            "report": self.report(job.id, owner) if job.status == "finished" else None,
        }

    def list(self, owner, limit=50):
        return self.scheduler.repository.list(owner, limit)

    def get(self, job_id, owner):
        return self.scheduler.repository.get(job_id, owner)

    def cancel(self, job_id, owner):
        return self.scheduler.cancel(job_id, owner)

    def report(self, job_id, owner):
        return self.scheduler.repository.report(job_id, owner)

    def compare(self, body, owner):
        return compute.compare(
            self.report(body.job_a, owner), self.report(body.job_b, owner), body.threshold_pct
        )

    def presets(self):
        return {
            "scenarios": [
                {
                    "name": "世界 BOSS 基准",
                    "type": "world_boss",
                    "rules": "active",
                    "seed": 20261124,
                    "runs": 10,
                    "loadouts": [{"name": "无装备 40 级", "level": 40}],
                    "targets": ["world_boss"],
                    "params": {"max_rounds": 50},
                }
            ]
        }

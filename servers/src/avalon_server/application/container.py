"""Composition root: one application owns each runtime and domain dependency graph."""

from __future__ import annotations

import json
import sqlite3
from contextlib import AsyncExitStack
from datetime import datetime, timezone

from ..domains.identity.repository import IdentityRepository
from ..domains.identity.service import IdentityService
from ..domains.rules.editing import RuleEditor
from ..domains.rules.management import RuleManager
from ..domains.rules.publication import RulePublication
from ..domains.rules.queries import RuleQueryService
from ..domains.rules.repository import RuleRepository
from ..domains.rules.runtime import RuleRuntime
from ..domains.rules.seed import RuleSeed
from ..domains.simulation.executor import SimulationExecutor
from ..domains.simulation.repository import JobRepository
from ..domains.simulation.scheduler import SimulationScheduler
from ..domains.simulation.service import SimulationService
from ..domains.simulation.snapshot import SnapshotService
from ..infrastructure.config import Settings
from ..infrastructure.database import Database
from ..infrastructure.events import EventBus
from ..infrastructure.ids import ItemIdAllocator
from ..infrastructure.models.rules import ItemRow
from ..infrastructure.unit_of_work import CoreUnitOfWork
from .game_services import compose_game


class ApplicationContainer:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.ready = False
        self.started_at = datetime.now(timezone.utc)
        self.events = EventBus()
        self.database = Database(settings.data_dir)
        self._resources: AsyncExitStack | None = None

    async def start(self) -> None:
        resources = AsyncExitStack()
        self._resources = resources
        try:
            await self.database.open()
            resources.push_async_callback(self.database.close)
            self.uow = CoreUnitOfWork()
            self.rule_repository = RuleRepository(self.uow)
            self.rule_runtime = RuleRuntime(self.rule_repository)
            self.uow.runtime = self.rule_runtime
            rule_dir = self.settings.rules_dir
            await RuleSeed(rule_dir, self.rule_repository).initialize()
            await self.rule_runtime.reload()
            manifest = json.loads((rule_dir / "manifest.json").read_text())
            highest = await ItemRow.all().order_by("-item_id").first()
            self.item_ids = ItemIdAllocator(
                self.settings.data_dir,
                max(manifest["item_id_high_water"], highest.item_id if highest else 0),
            )
            self.rule_editor = RuleEditor(
                self.rule_repository, self.rule_runtime, self.uow, self.item_ids, events=self.events
            )
            self.rule_publication = RulePublication(
                self.rule_repository, self.rule_runtime, self.uow, self.rule_editor
            )
            self.rule_management = RuleManager(self.rule_editor, self.rule_repository, self.uow)
            self.rule_queries = RuleQueryService(self.rule_runtime, self.rule_editor)
            self.identity = IdentityService(
                IdentityRepository(),
                self.uow,
                service_tokens=self.settings.service_tokens,
                web_cookie_secure=self.settings.web_cookie_secure,
            )
            await self.identity.initialize()
            self.game_services = compose_game(
                runtime=self.rule_runtime,
                uow=self.uow,
                rule_editor=self.rule_editor,
                item_ids=self.item_ids,
            )
            await self.game_services.overrides.initialize()
            await self.game_services.sponsor.backfill_gem_item_ids()
            self.game = self.game_services.game
            self.statistics = self.game_services.statistics
            self.job_repository = JobRepository(self.settings.data_dir / "sim/jobs.db")
            self.simulation_scheduler = SimulationScheduler(
                self.job_repository,
                SimulationExecutor(self.job_repository),
                workers=self.settings.sim_workers,
            )
            resources.push_async_callback(self.simulation_scheduler.stop)
            self.simulation_scheduler.start()
            self.simulation = SimulationService(
                SnapshotService(self.rule_repository, self.uow), self.simulation_scheduler
            )
            await resources.enter_async_context(self.game_services.background_tasks())
            self.ready = True
        except BaseException:
            await self.stop()
            raise

    async def stop(self) -> None:
        self.ready = False
        if self._resources is not None:
            resources, self._resources = self._resources, None
            await resources.aclose()

    async def health(self) -> dict:
        databases = (
            await self.database.health()
            if self.database.opened
            else {"core": False, "stats": False}
        )
        rules = self.rule_runtime.get() if hasattr(self, "rule_runtime") else None
        scheduler = getattr(self, "simulation_scheduler", None)
        jobs = getattr(self, "job_repository", None)
        simulation_ok = scheduler is not None and scheduler.running
        pending = 0
        if jobs and jobs.db is not None:
            try:
                pending = jobs.pending_count()
            except sqlite3.Error:
                simulation_ok = False
        else:
            simulation_ok = False
        return {
            "service": "backend",
            "version": "0.2.0",
            "ok": self.ready and all(databases.values()) and rules is not None and simulation_ok,
            "rules_version": rules.version_id if rules else None,
            "databases": databases,
            "simulation": {"ok": simulation_ok, "pending": pending},
        }

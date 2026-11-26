"""Version snapshots owned by one backend application, pinned per transaction."""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
from contextvars import ContextVar

from avalon_engine.ruleset import RuleSet


class RuleRuntime:
    def __init__(self, repository):
        self.repository = repository
        self._current: RuleSet | None = None
        self._staged = ContextVar("staged_rules", default=None)
        self._pinned = ContextVar("pinned_rules", default=None)
        self._simulation = ContextVar("simulation_rules", default=None)

    def get(self) -> RuleSet | None:
        simulation = self._simulation.get()
        if simulation is not None:
            return simulation
        task = asyncio.current_task()
        stage = self._staged.get()
        while stage is not None and stage["owner"] is task:
            if "rules" in stage:
                return stage["rules"]
            stage = stage["parent"]
        pinned = self._pinned.get()
        if pinned is not None and pinned[0] is task:
            return pinned[1]
        return self._current

    @contextmanager
    def using(self, rules: RuleSet):
        token = self._simulation.set(rules)
        try:
            yield
        finally:
            self._simulation.reset(token)

    @contextmanager
    def pinned(self):
        token = self._pinned.set((asyncio.current_task(), self.get()))
        try:
            yield
        finally:
            self._pinned.reset(token)

    @contextmanager
    def staged(self):
        parent = self._staged.get()
        task = asyncio.current_task()
        if parent is not None and parent["owner"] is not task:
            parent = None
        stage = {"owner": task, "parent": parent}
        token = self._staged.set(stage)
        try:
            yield
        except BaseException:
            raise
        else:
            if "rules" in stage:
                if parent is not None:
                    parent["rules"] = stage["rules"]
                else:
                    self._current = stage["rules"]
        finally:
            self._staged.reset(token)

    async def reload(self) -> RuleSet | None:
        rules = await self.repository.load_active()
        stage = self._staged.get()
        if stage is not None and stage["owner"] is asyncio.current_task():
            stage["rules"] = rules
        else:
            self._current = rules
        return rules

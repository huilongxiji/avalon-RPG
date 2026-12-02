"""Atomic publication updates rules and removes deleted equipment ownership together."""

from __future__ import annotations

from avalon_contracts.errors import GameError
from avalon_contracts.events import RULES_ACTIVATED
from avalon_contracts.rules.version import RuleVersionInfo

from .editing import atomic_edit, info
from .item_removal import ItemRemovalRepository
from .repository import ARCHIVED
from .validation import compile_rules


class RulePublication:
    def __init__(self, repository, runtime, uow, editor):
        self.repository, self.runtime, self.uow, self.editor = repository, runtime, uow, editor
        self.item_removal = ItemRemovalRepository()

    def forget_cache(self):
        self.editor.forget_cache()

    @atomic_edit
    async def activate_draft(self, *, actor: str) -> RuleVersionInfo:
        (row, _, _) = await self.editor.active()
        return info(row)

    async def _legacy_activate_draft(self, *, actor: str) -> RuleVersionInfo:
        (row, data, _) = await self.editor.draft()
        result = await self.editor.validate()
        if not result.ok:
            raise GameError(
                "rules_invalid",
                "校验没有通过，不能激活：" + result.problems[0],
                problems=result.problems,
            )
        previous = await self.repository.active_version_id()
        before = await self.editor.frozen_data(previous) if previous is not None else None
        await self.item_removal.purge_removed_items(before, data, version_id=row.id, actor=actor)
        await self.repository.activate_version(row.id, actor=actor)
        self.editor.forget_cache()
        await self.runtime.reload()
        self.editor.notify_change(RULES_ACTIVATED, version_id=row.id)
        return info(await self.repository.version(row.id))

    @atomic_edit
    async def rollback(self, version_id: int, *, actor: str) -> RuleVersionInfo:
        row = await self.repository.version(version_id)
        if row is None or row.status != ARCHIVED:
            raise GameError("invalid", "只能回滚到已归档的版本")
        previous = await self.repository.active_version_id()
        before = await self.editor.frozen_data(previous) if previous is not None else None
        data = await self.editor.frozen_data(version_id)
        compile_rules(data, version_id)
        await self.item_removal.purge_removed_items(
            before, data, version_id=version_id, actor=actor
        )
        await self.repository.activate_version(version_id, actor=actor)
        self.editor.forget_cache()
        await self.repository.audit(
            version=row, actor=actor, action="rollback", target=f"版本 {version_id}"
        )
        await self.runtime.reload()
        self.editor.notify_change(RULES_ACTIVATED, version_id=version_id)
        return info(await self.repository.version(version_id))

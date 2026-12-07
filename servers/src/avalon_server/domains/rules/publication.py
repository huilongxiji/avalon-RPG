"""Atomic publication updates rules and removes deleted equipment ownership together."""

from __future__ import annotations

from dataclasses import replace

from avalon_contracts.errors import GameError
from avalon_contracts.events import RULES_ACTIVATED
from avalon_contracts.rules.item import ItemDef
from avalon_contracts.rules.version import RuleVersionInfo
from avalon_engine.data import RuleData
from avalon_server.infrastructure.models.game import SponsorGem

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

    async def _preserve_sponsor_gems(
        self, before: RuleData | None, target: RuleData
    ) -> tuple[RuleData, bool]:
        """回滚历史快照时，自动合并保留所有现存定制宝石定义，防止玩家定制宝石与功能记录被误删。"""
        gems = await SponsorGem.all()
        if not gems:
            return (target, False)

        before_by_id = {i.id: i for i in (before.items if before else [])}
        before_by_name = {i.name: i for i in (before.items if before else [])}
        items = list(target.items)
        changed = False

        for gem in gems:
            source = (
                before_by_id.get(gem.item_id) if gem.item_id is not None else None
            ) or before_by_name.get(gem.name)
            if source is None:
                existing_match = next(
                    (
                        i
                        for i in items
                        if (gem.item_id is not None and i.id == gem.item_id) or i.name == gem.name
                    ),
                    None,
                )
                if existing_match is not None:
                    source = existing_match
                else:
                    gid = (
                        gem.item_id
                        if gem.item_id is not None and all(i.id != gem.item_id for i in items)
                        else await self.editor.item_ids.next_item_id()
                    )
                    source = ItemDef(id=gid, name=gem.name, slot="gem", price=0, sponsor=True)

            idx_by_id = next((n for (n, i) in enumerate(items) if i.id == source.id), None)
            if idx_by_id is not None:
                if items[idx_by_id].name != gem.name and all(
                    i.name != gem.name or i.id == source.id for i in items
                ):
                    items[idx_by_id] = items[idx_by_id].model_copy(
                        update={"name": gem.name, "slot": "gem", "sponsor": True}
                    )
                    changed = True
            else:
                if any(i.name == source.name for i in items):
                    # 若旧快照中恰好存在同名装备，复用旧快照中的宝石项并对齐定制宝石的 item_id
                    match = next(i for i in items if i.name == source.name)
                    if gem.item_id != match.id:
                        await SponsorGem.filter(name=gem.name).update(item_id=match.id)
                    continue
                items.append(source.model_copy(update={"name": gem.name, "slot": "gem", "sponsor": True}))
                changed = True

            if gem.item_id != source.id:
                await SponsorGem.filter(name=gem.name).update(item_id=source.id)

        return (replace(target, items=items) if changed else target, changed)

    @atomic_edit
    async def rollback(self, version_id: int, *, actor: str) -> RuleVersionInfo:
        from .management import validate as validate_business

        row = await self.repository.version(version_id)
        if row is None or row.status != ARCHIVED:
            raise GameError("invalid", "只能回滚到已归档的版本")
        previous = await self.repository.active_version_id()
        before = await self.editor.frozen_data(previous) if previous is not None else None
        data = await self.editor.frozen_data(version_id)
        (data, gems_merged) = await self._preserve_sponsor_gems(before, data)
        validate_business(data)
        compile_rules(data, version_id)
        if gems_merged:
            await self.repository.replace_rows(version_id, data, ["items"])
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

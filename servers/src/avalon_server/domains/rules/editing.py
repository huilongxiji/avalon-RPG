"""Draft editing and publication use cases; caches belong to one application."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import fields, replace
from functools import wraps
from typing import Any

from avalon_contracts.errors import GameError
from avalon_contracts.events import RULES_ACTIVATED, RULES_DRAFT_CHANGED, Event
from avalon_contracts.rules.formula import REQUIRED_FORMULAS, FormulaDef
from avalon_contracts.rules.item import ItemDef
from avalon_contracts.rules.setting import SettingDef
from avalon_contracts.rules.version import DiffEntry, RuleVersionInfo, ValidateResult
from avalon_engine.data import RuleData
from avalon_engine.ruleset import RuleError, RuleSet
from avalon_server.infrastructure.models.rules import RuleVersion

from .comparison import diff
from .item_removal import remove_items
from .validation import compile_rules, self_test


def atomic_edit(function):

    @wraps(function)
    async def run(self, *args, **kwargs):
        async with self.uow.rules_transaction():
            self.uow.on_rollback(self.forget_cache)
            return await function(self, *args, **kwargs)

    return run


def info(row: RuleVersion) -> RuleVersionInfo:
    return RuleVersionInfo(
        id=row.id,
        parent_id=row.parent_id,
        status=row.status,
        note=row.note,
        created_by=row.created_by,
        created_at=row.created_at,
        activated_at=row.activated_at,
    )


def _dump(obj: Any) -> Any:
    return (
        obj.model_dump(mode="json", by_alias=True, exclude_none=True) if obj is not None else None
    )


class RuleEditor:
    def __init__(self, repository, runtime, uow, item_ids, events=None):
        (self.repository, self.runtime, self.uow, self.item_ids) = (
            repository,
            runtime,
            uow,
            item_ids,
        )
        self.events = events
        self._frozen = {}
        self._draft = None

    def notify_change(self, event_type=RULES_DRAFT_CHANGED, **data):
        if self.events is not None:
            event = Event(type=event_type, data=data)
            self.uow.on_commit(lambda: self.events.publish(event))

    def forget_cache(self) -> None:
        """换了数据库（测试里每次新建内存库）时清掉按版本号缓存的数据，免得拿到别的库里同号版本的内容。"""
        self._frozen.clear()
        self._draft = None

    @atomic_edit
    async def draft_row(self) -> RuleVersion | None:
        return await self.repository.draft_row()

    @atomic_edit
    async def frozen_data(self, version_id: int) -> RuleData:
        if version_id not in self._frozen:
            self._frozen[version_id] = await self.repository.load_data(version_id)
        return self._frozen[version_id]

    @atomic_edit
    async def draft(self) -> tuple[RuleVersion, RuleData, RuleSet]:
        """当前草稿（没有草稿时报错）。"""
        row = await self.draft_row()
        if row is None:
            raise GameError("rules_not_draft", "现在没有草稿，请先点「新建草稿」")
        if self._draft is None or self._draft[0] != row.id:
            data = await self.repository.load_data(row.id)
            self._draft = (row.id, data, compile_rules(data, row.id))
        return (row, self._draft[1], self._draft[2])

    @atomic_edit
    async def parent_of(self, row: RuleVersion) -> RuleData | None:
        parent_id = row.parent_id
        return await self.frozen_data(parent_id) if parent_id else None

    @atomic_edit
    async def create_draft(self, *, actor: str, note: str = "") -> RuleVersionInfo:
        existing = await self.draft_row()
        if existing is not None:
            raise GameError(
                "rules_conflict", f"已经有一个草稿（版本 {existing.id}），请先激活或放弃它"
            )
        active = await self.repository.active_version_id()
        if active is None:
            raise GameError("not_found", "规则库尚未初始化，请先导入并激活首个规则版本，再创建草稿")
        data = await self.frozen_data(active)
        version_id = await self.repository.save_version(
            data, actor=actor, note=note or "网站修改", parent_id=active
        )
        row = await self.repository.version(version_id)
        await self.repository.audit(
            version=row,
            actor=actor,
            action="create_draft",
            target=f"版本 {version_id}",
            before={"parent": active},
        )
        self.notify_change(version_id=version_id)
        return info(row)

    @atomic_edit
    async def discard_draft(self, *, actor: str) -> None:
        """放弃草稿：版本记录和审计留着（状态改为已放弃），数据删掉。"""
        (row, _, _) = await self.draft()
        async with self.uow.transaction():
            await self.repository.discard(row)
            await self.repository.audit(
                version=row, actor=actor, action="discard", target=f"版本 {row.id}"
            )
        self._draft = None
        self.notify_change()

    @atomic_edit
    async def commit_draft(
        self,
        row: RuleVersion,
        data: RuleData,
        only: list[str],
        *,
        actor: str,
        action: str,
        target: str,
        before: Any = None,
        after: Any = None,
    ) -> RuleSet:
        """编译检查通过后才写入；写入和审计在一个事务里。"""
        rules = compile_rules(data, row.id)
        async with self.uow.transaction():
            await self.repository.commit_draft(
                row,
                data,
                only,
                actor=actor,
                action=action,
                target=target,
                before=before,
                after=after,
            )
        self._draft = (row.id, data, rules)
        self.notify_change(version_id=row.id)
        return rules

    @atomic_edit
    async def save_item(self, item_id: int | None, item: ItemDef, *, actor: str) -> ItemDef:
        """item_id 为 None 时新建（编号自动取最大编号 + 1），否则修改这件装备（编号不能改）。"""
        (row, data, _) = await self.draft()
        items = list(data.items)
        if item_id is None:
            item = item.model_copy(update={"id": await self.item_ids.next_item_id()})
            items.append(item)
            (before, action) = (None, "create_item")
        else:
            index = next((n for (n, i) in enumerate(items) if i.id == item_id), None)
            if index is None:
                raise GameError("not_found", f"没有编号为 {item_id} 的装备")
            (before, action) = (_dump(items[index]), "edit_item")
            item = item.model_copy(update={"id": item_id})
            items[index] = item
        item = item.model_copy(update={"stats": {k: v for (k, v) in item.stats.items() if v}})
        items = [item if i.id == item.id else i for i in items]
        await self.commit_draft(
            row,
            replace(data, items=items),
            ["items"],
            actor=actor,
            action=action,
            target=f"装备 {item.id} {item.name}",
            before=before,
            after=_dump(item),
        )
        return item

    @atomic_edit
    async def delete_item(self, item_id: int, *, actor: str) -> None:
        from .management import validate as validate_business

        (row, data, _) = await self.draft()
        item = next((i for i in data.items if i.id == item_id), None)
        if item is None:
            raise GameError("not_found", f"没有编号为 {item_id} 的装备")
        (candidate, categories, removed) = remove_items(data, {item_id})
        validate_business(candidate)
        await self.commit_draft(
            row,
            candidate,
            categories,
            actor=actor,
            action="delete_item",
            target=f"装备 {item_id} {item.name}",
            before=_dump(item),
            after={"removed": removed},
        )

    @atomic_edit
    async def save_formula(
        self, name: str | None, formula: FormulaDef, *, actor: str
    ) -> FormulaDef:
        """name 为 None 时新建，否则修改名为 name 的公式（不是内置公式时可以改代号）。"""
        (row, data, rules) = await self.draft()
        formulas = list(data.formulas)
        taken = {f.name for f in formulas}
        if name is None:
            if formula.name in taken:
                raise GameError("invalid", f"已经有代号为 {formula.name} 的公式")
            formulas.append(formula)
            (before, action) = (None, "create_formula")
        else:
            index = next((n for (n, f) in enumerate(formulas) if f.name == name), None)
            if index is None:
                raise GameError("not_found", f"没有公式 {name}")
            old = formulas[index]
            if name in REQUIRED_FORMULAS:
                if formula.name != name:
                    raise GameError("invalid", "战斗计算要用的内置公式不能改代号")
                if list(formula.params) != list(old.params):
                    raise GameError(
                        "invalid",
                        f"战斗计算要用的内置公式不能增删或改名变量（战斗按这些变量名传值），变量必须是：{'、'.join(old.params)}",
                    )
            elif formula.name != name:
                if formula.name in taken:
                    raise GameError("invalid", f"已经有代号为 {formula.name} 的公式")
                callers = [
                    f.title or f.name for f in rules.formulas.values() if name in f.expr.calls
                ]
                if callers:
                    raise GameError(
                        "invalid", f"这些公式调用了它，不能改代号：{'、'.join(callers)}"
                    )
            formulas[index] = formula
            (before, action) = (_dump(old), "edit_formula")
        await self.commit_draft(
            row,
            replace(data, formulas=formulas),
            ["formulas"],
            actor=actor,
            action=action,
            target=f"公式 {formula.name}",
            before=before,
            after=_dump(formula),
        )
        return formula

    @atomic_edit
    async def delete_formula(self, name: str, *, actor: str) -> None:
        (row, data, rules) = await self.draft()
        old = next((f for f in data.formulas if f.name == name), None)
        if old is None:
            raise GameError("not_found", f"没有公式 {name}")
        if name in REQUIRED_FORMULAS:
            raise GameError("invalid", "战斗计算要用的内置公式不能删除")
        callers = [f.title or f.name for f in rules.formulas.values() if name in f.expr.calls]
        if callers:
            raise GameError("invalid", f"这些公式调用了它，不能删除：{'、'.join(callers)}")
        await self.commit_draft(
            row,
            replace(data, formulas=[f for f in data.formulas if f.name != name]),
            ["formulas"],
            actor=actor,
            action="delete_formula",
            target=f"公式 {name}",
            before=_dump(old),
        )

    @atomic_edit
    async def save_setting(self, key: str, setting: SettingDef, *, actor: str) -> SettingDef:
        """只修改已定义的游戏设定，整个草稿通过校验才保存。"""
        from avalon_engine.game_defaults import ALL_DEFAULTS

        if key not in ALL_DEFAULTS or setting.key != key:
            raise GameError("invalid", "只能修改已有的游戏设定，不能更改代号")
        (row, data, _) = await self.draft()
        old = next((s for s in data.settings if s.key == key), None)
        settings = [s for s in data.settings if s.key != key] + [setting]
        await self.commit_draft(
            row,
            replace(data, settings=settings),
            ["settings"],
            actor=actor,
            action="edit_setting",
            target=f"设定 {key}",
            before=_dump(old),
            after=_dump(setting),
        )
        return setting

    @atomic_edit
    async def save_settings(self, changes: list[SettingDef], *, actor: str) -> list[SettingDef]:
        """年卡表单一次提交全部字段，一起校验和保存。"""
        from avalon_engine.game_defaults import ALL_DEFAULTS

        keys = {s.key for s in changes}
        if (
            not changes
            or len(changes) > len(ALL_DEFAULTS)
            or len(keys) != len(changes)
            or (not keys <= ALL_DEFAULTS.keys())
        ):
            raise GameError("invalid", "设定不能为空、重复或包含未知代号")
        (row, data, _) = await self.draft()
        before = [_dump(s) for s in data.settings if s.key in keys]
        settings = [s for s in data.settings if s.key not in keys] + changes
        await self.commit_draft(
            row,
            replace(data, settings=settings),
            ["settings"],
            actor=actor,
            action="edit_settings",
            target="游戏设定",
            before=before,
            after=[_dump(s) for s in changes],
        )
        return changes

    @atomic_edit
    async def apply_to_live(
        self, mutate: Callable[[RuleData], RuleData], *, actor: str, note: str
    ) -> int:
        """游戏指令需要马上改规则时用（例如超管做一颗定制宝石要新增一件装备）：
        在当前生效版本上改好，存成新版本并立即激活；有草稿时草稿里也做同样的修改，激活草稿时不会丢掉。"""
        active = await self.repository.active_version_id()
        if active is None:
            raise GameError("not_found", "还没有生效的规则版本")
        data = mutate(await self.frozen_data(active))
        compile_rules(data, None)
        version_id = await self.repository.save_version(
            data, actor=actor, note=note, activate=True, parent_id=active
        )
        self._frozen[version_id] = data
        row = await self.draft_row()
        if row is not None:
            draft_data = mutate(await self.repository.load_data(row.id))
            await self.commit_draft(
                row,
                draft_data,
                [f.name for f in fields(RuleData)],
                actor=actor,
                action="sync",
                target=note,
            )
        await self.runtime.reload()
        self.notify_change(RULES_ACTIVATED, version_id=version_id)
        return version_id

    @atomic_edit
    async def draft_diff(self) -> list[DiffEntry]:
        (row, data, rules) = await self.draft()
        return diff(await self.parent_of(row), data, rules)

    @atomic_edit
    async def item_marks(self) -> tuple[set[int], set[int]]:
        """草稿里改过的装备、新建的装备（卡片上的标记）。"""
        changed: set[int] = set()
        added: set[int] = set()
        for entry in await self.draft_diff():
            if entry.category == "items":
                (added if entry.change == "added" else changed).add(int(entry.key))
        return (changed, added)

    @atomic_edit
    async def validate(self) -> ValidateResult:
        from .management import validate as validate_business

        (_, data, _) = await self.draft()
        try:
            validate_business(data)
            rules = data.compile()
        except RuleError as exc:
            return ValidateResult(ok=False, problems=exc.problems)
        except GameError as exc:
            return ValidateResult(ok=False, problems=exc.detail.get("problems", [str(exc)]))
        (problems, battles) = await asyncio.to_thread(self_test, rules)
        return ValidateResult(ok=not problems, problems=problems, battles=battles)

    @atomic_edit
    async def versions(self) -> list[RuleVersionInfo]:
        return [info(r) for r in await self.repository.versions()]

    @atomic_edit
    async def state(self) -> dict[str, Any]:
        active = await self.repository.version(await self.repository.active_version_id())
        row = await self.draft_row()
        changes = len(await self.draft_diff()) if row else 0
        return {
            "active": info(active) if active else None,
            "draft": info(row) if row else None,
            "changes": changes,
        }

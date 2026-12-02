"""Read models and expression previews for the rules administration UI."""

from avalon_contracts.api.rules_admin import EditMeta, StatInfo
from avalon_contracts.errors import GameError
from avalon_contracts.rules.item import DAMAGE_LABELS, SLOT_LABELS
from avalon_contracts.rules.setting import SettingDef
from avalon_engine.expr import ExprError, compile_expr
from avalon_engine.game_defaults import ALL_DEFAULTS, BATTLE_LABELS, LABELS

from .editing import atomic_edit
from .explain import Explainer
from .views import formula_list, formula_ref, item_detail, item_groups


class RuleQueryService:
    def __init__(self, runtime, editor):
        (self.runtime, self.editor) = (runtime, editor)
        self.uow = editor.uow

    def forget_cache(self):
        self.editor.forget_cache()

    def current(self):
        rules = self.runtime.get()
        if rules is None:
            return {"version_id": None, "counts": {}}
        names = (
            "items",
            "sets",
            "effects",
            "monsters",
            "dungeons",
            "props",
            "recipes",
            "prop_recipes",
        )
        return {
            "version_id": rules.version_id,
            "counts": {name: len(getattr(rules, name)) for name in names},
        }

    @atomic_edit
    async def reload(self):
        async with self.editor.uow.transaction():
            await self.runtime.reload()
        return self.current()

    @atomic_edit
    async def pick(self, draft=False):
        if draft and await self.editor.draft_row() is not None:
            return (await self.editor.draft())[2]
        rules = self.runtime.get()
        if rules is None:
            raise GameError("not_found", "规则库尚未初始化")
        return rules

    @atomic_edit
    async def items(self, draft=False):
        rules = await self.pick(draft)
        if draft and await self.editor.draft_row() is not None:
            (changed, added) = await self.editor.item_marks()
            return item_groups(rules, changed=changed, added=added)
        return item_groups(rules)

    @atomic_edit
    async def item(self, item_id, draft=False):
        rules = await self.pick(draft)
        if item_id not in rules.items:
            raise GameError("not_found", f"没有编号为 {item_id} 的装备")
        return item_detail(rules, item_id)

    @atomic_edit
    async def formulas(self, draft=False):
        return formula_list(await self.pick(draft))

    @atomic_edit
    async def formula(self, name, draft=False):
        return formula_ref(await self.pick(draft), name)

    @atomic_edit
    async def meta(self, draft=False):
        rules = await self.pick(draft)
        return EditMeta(
            version_id=rules.version_id,
            stats=[
                StatInfo(key=k, name=v.name, percent=v.percent) for (k, v) in rules.stats.items()
            ],
            slots=dict(SLOT_LABELS),
            damage_types=dict(DAMAGE_LABELS),
            sets=list(rules.sets),
        )

    @atomic_edit
    async def settings(self, draft=False):
        rules = await self.pick(draft)
        all_labels = {**BATTLE_LABELS, **LABELS}
        return [
            SettingDef(key=k, value=rules.setting(k, v), description=all_labels.get(k, k))
            for (k, v) in ALL_DEFAULTS.items()
        ]

    @atomic_edit
    async def expr_check(self, body):
        rules = self.runtime.get()
        if body.formulas and await self.editor.draft_row() is not None:
            (_, _, rules) = await self.editor.draft()
        signatures = (
            {name: f.params for (name, f) in rules.formulas.items()}
            if body.formulas and rules
            else None
        )
        try:
            compile_expr(body.expr, set(body.names) if body.names is not None else None, signatures)
        except ExprError as exc:
            return {"ok": False, "message": str(exc), "readable": ""}
        try:
            readable = Explainer(rules, labels=body.labels).expr(body.expr)
        except Exception:
            readable = ""
        return {"ok": True, "message": "", "readable": readable}

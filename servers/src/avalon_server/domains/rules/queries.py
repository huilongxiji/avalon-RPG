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
        # 无草稿实时生效模式：始终读取在线最新编译规则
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


    @atomic_edit
    async def expr_eval(self, body) -> dict:
        """在线沙盒试算公式或效果表达式：支持自定义变量、自身/目标面板属性、层数及调用任意已有公式。"""
        from avalon_engine.expr import FORMULAS_KEY, ExprRuntimeError, ZeroDict

        rules = await self.pick()
        signatures = {name: f.params for (name, f) in rules.formulas.items()}
        try:
            compiled = compile_expr(
                body.expr,
                set(body.names) if body.names is not None else None,
                signatures,
            )
        except ExprError as exc:
            return {"ok": False, "message": str(exc), "readable": "", "value": None}

        try:
            readable = Explainer(rules, labels=body.labels).expr(body.expr)
        except Exception:
            readable = ""

        ctx = body.context or {}
        self_stats = ZeroDict({k: s.default for k, s in rules.stats.items()})
        self_stats.update({
            "hp": 2000, "atk": 300, "defense": 100, "agi": 80, "mp": 200, "crit": 25, "crit_dmg": 150,
            **(ctx.get("self_stats") or {}),
        })
        foe_stats = ZeroDict({k: s.default for k, s in rules.stats.items()})
        foe_stats.update({
            "hp": 5000, "atk": 220, "defense": 120, "magic_resist": 80, "agi": 60,
            **(ctx.get("foe_stats") or {}),
        })
        self_stacks = ZeroDict(ctx.get("self_stacks") or {})
        foe_stacks = ZeroDict(ctx.get("foe_stacks") or {})
        dmg_type = str(ctx.get("damage_type") or "physical")
        env: dict = {
            FORMULAS_KEY: rules.formulas,
            "round_no": int(ctx.get("round_no", 1)),
            "pieces": int(ctx.get("pieces", 2)),
            "self": ZeroDict({
                **self_stats,
                "panel": self_stats,
                "base": ZeroDict(self_stats),
                "stacks": self_stacks,
                "vars": ZeroDict(ctx.get("self_vars") or {}),
                "hp_now": float(ctx.get("self_hp_now", self_stats["hp"])),
                "hp_max": float(self_stats["hp"]),
                "shield": float(ctx.get("self_shield", 0)),
                "level": int(ctx.get("self_level", 50)),
                "is_player": True,
                "is_world_boss": False,
            }),
            "foe": ZeroDict({
                **foe_stats,
                "panel": foe_stats,
                "base": ZeroDict(foe_stats),
                "stacks": foe_stacks,
                "vars": ZeroDict(),
                "hp_now": float(ctx.get("foe_hp_now", foe_stats["hp"])),
                "hp_max": float(foe_stats["hp"]),
                "shield": float(ctx.get("foe_shield", 0)),
                "level": int(ctx.get("foe_level", 50)),
                "is_player": False,
                "is_world_boss": bool(ctx.get("is_world_boss", False)),
            }),
            "hit": ZeroDict({
                "damage": float(ctx.get("hit_damage", 300)),
                "crit": bool(ctx.get("hit_crit", False)),
                "dodged": False,
                "magic": dmg_type == "magic",
                "physical": dmg_type == "physical",
                "precision": dmg_type == "precision",
                "saved": False,
                "multi": False,
                "true_part": 0,
                "precision_crit_dmg": 0,
                "by": ZeroDict(),
            }),
            "seg": ZeroDict({"damage": float(ctx.get("hit_damage", 300)), "kind_magic": dmg_type == "magic", "chase": False}),
            "dealt": ZeroDict({"amount": float(ctx.get("hit_damage", 300)), "attack": True, "by": ZeroDict()}),
            "stack": ZeroDict({"count": 1, "adding": 1, "max": 6}),
            "weapon": ZeroDict({
                "physical": dmg_type == "physical",
                "magic": dmg_type == "magic",
                "precision": dmg_type == "precision",
                "id": int(ctx.get("weapon_id", 0)),
            }),
            "last": ZeroDict({"prevented": False, "count": 0, "damage": 0}),
        }
        for k, v in (ctx.get("vars") or {}).items():
            env[k] = v
        try:
            raw_val = compiled(env)
            if isinstance(raw_val, bool):
                out_val: int | float | bool = raw_val
            elif isinstance(raw_val, (int, float)):
                out_val = int(raw_val) if float(raw_val).is_integer() else round(float(raw_val), 4)
            else:
                out_val = float(raw_val)
            return {"ok": True, "message": "", "readable": readable, "value": out_val}
        except (ExprRuntimeError, ArithmeticError, ValueError, TypeError) as exc:
            return {"ok": False, "message": f"试算运行出错：{exc}", "readable": readable, "value": None}

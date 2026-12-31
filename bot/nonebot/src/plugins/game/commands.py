"""旧指令及别名的完整清单和参数解析。只构造接口请求，不读数据库、不计算游戏规则。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from pydantic import ValidationError

from sdk import BY_KEY
from sdk import ApiError as GameError

SLOTS = {"武器": "weapon", "护甲": "armor", "手镯": "bracelet", "项链": "necklace", "宝石": "gem"}
FEATURES = {"保底": "pity", "减少副本体力消耗": "stamina", "体力": "stamina", "必遇": "boss",
            "掉率": "drop_pct", "装备掉率": "drop_pct", "祝福": "bless", "金币": "coin_pct",
            "副本金币": "coin_pct", "经验": "exp_pct", "副本经验": "exp_pct", "连战": "chain", "探寻": "explore"}


@dataclass(frozen=True)
class Command:
    name: str
    usage: str = ""
    aliases: tuple[str, ...] = ()
    admin: bool = False
    group: str = "其他"


COMMANDS = (
    Command("签到", aliases=("打卡",), group="角色"), Command("面板", group="角色"), Command("个人信息", group="角色"),
    Command("背包", group="背包"), Command("整理背包", group="背包"),
    Command("查看", "<部位>", tuple("查看" + s for s in SLOTS), group="背包"),
    Command("装备详情", "<背包序号>", group="背包"), Command("装备", "<背包序号>", group="背包"),
    Command("卸下", "<部位>", group="背包"),
    Command("强化", "<部位> [目标等级]", tuple("强化" + s for s in SLOTS if s != "宝石"), group="背包"),
    Command("淬炼", "<部位>", tuple("淬炼" + s for s in SLOTS if s != "宝石"), group="背包"),
    Command("出售", "<背包序号> [数量]", group="背包"), Command("批量出售", "<背包序号> <背包序号> ...", group="背包"),
    Command("分解", "<背包序号> [数量]", group="背包"), Command("背包扩容", "<背包序号>", group="背包"),
    Command("合成", "[配方编号]", group="背包"), Command("仓库", group="背包"),
    Command("使用", "<编号> [数量或选择]", group="背包"), Command("道具合成", "[产物名称] [数量]", group="背包"),
    Command("商城", "土罐 [副本编号] [数量] / 世界币 [商品编号] [数量]", group="交易"),
    Command("兑换", "<兑换码>"), Command("兑换码"),
    Command("副本", "[编号]", group="副本"), Command("副本图鉴", "<编号>", group="副本"),
    Command("清扫", "<副本编号>", ("副本清扫",), group="副本"), Command("战报详情", "[页码]", group="副本"),
    Command("爬塔", group="副本"), Command("爬塔选择", "[副本编号 序号]", group="副本"),
    Command("世界BOSS", aliases=("世界boss",), group="副本"), Command("世界排行榜", group="副本"),
    Command("市场", group="交易"), Command("详情", "<挂单编号>", group="交易"),
    Command("上架", "<背包序号> [数量] <单价>", group="交易"), Command("购买", "<挂单编号> [数量]", group="交易"),
    Command("下架", "<挂单编号>", group="交易"), Command("帮助", "[?]", aliases=("菜单", "help")),
    Command("背包菜单"), Command("超管菜单", admin=True),
    Command("给代币", "<目标> <数量或-全部>", admin=True), Command("给世界币", "<目标> <数量或-全部>", admin=True),
    Command("给体力", "<目标> <数量或-全部>", admin=True), Command("给经验", "<目标> <数量或-全部>", admin=True),
    Command("给保底", "<目标> <数量或-全部>", admin=True),
    Command("给爬塔", "<目标> <数量>", ("给爬塔次数",), admin=True),
    Command("给物品", "<目标> <物品名或编号> [数量]", admin=True),
    Command("批量给物品", "<目标> <编号> <编号> ...", admin=True),
    Command("删除物品", "<目标> <名称> [+强化等级] [数量或全部]", ("删物品",), admin=True),
    Command("删除装备", "<目标> <部位>", ("删装备",), admin=True),
    Command("给道具", "<目标> <名称> [数量]", admin=True),
    Command("删除道具", "<目标> <名称> [数量或全部]", ("删道具",), admin=True),
    Command("生成兑换码", "<名称> [数量]", admin=True), Command("补签", "<目标> [天数或全部]", admin=True),
    Command("必遇", "[关闭] <目标>", admin=True), Command("节日福利", "<物品名> <数量> / 关闭", admin=True),
    Command("用户列表", admin=True), Command("给周卡", "<目标>", admin=True),
    Command("给月卡", "<目标>", admin=True), Command("给年卡", "<目标>", admin=True),
    Command("定制宝石", "<目标> <名称> <功能> ...", admin=True), Command("删除定制宝石", "<名称>", admin=True),
    Command("定制宝石列表", admin=True), Command("创建定制宝石", "<名称> <功能> ...", admin=True),
    Command("修改定制宝石", "<名称> <功能> ...", admin=True), Command("发放定制宝石", "<目标> <名称>", admin=True),
)
BY_NAME = {name: command for command in COMMANDS for name in (command.name, *command.aliases)}


@dataclass
class Parsed:
    key: str
    path: dict = field(default_factory=dict)
    body: dict = field(default_factory=dict)
    query: dict = field(default_factory=dict)


class Usage(Exception):
    """参数不对时回复的文字（沿用旧版写法）；quote=True 时引用触发的消息。"""

    def __init__(self, message: str, *, quote: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.quote = quote


_TARGET = "<@/openid/全服>"
_OPENID = re.compile(r"^(?=.*[A-Za-z])(?=.*\d)[A-Za-z0-9]+$")
_ENHANCE = re.compile(r"^[+＋](\d+)$")
MARKET_USAGE = "市场 查看在售装备\n详情 <编号>\n上架 <背包序号> [数量] <单价>\n购买 <编号> [数量]\n下架 <编号>"
SHOP_USAGE = "用法: 商城 土罐 [副本编号] [数量]\n用法: 商城 世界币 [商品编号] [数量]\n省略编号查看在售商品、价格和库存"
ENHANCE_USAGE = "用法: 强化武器[目标等级]\n部位: 武器/护甲/手镯/项链（宝石不可强化）\n不填目标则强化 1 级"
TEMPER_USAGE = "用法: 淬炼武器\n部位: 武器/护甲/手镯/项链（宝石不可淬炼）\n仅限5本及以上副本的装备，消耗该副本隐秘宝石与34%基准强化代币"
STATIC = {  # 不调用接口、直接回复的写法
    "兑换码": "用法: 兑换 <兑换码>",
}
ADMIN_USAGE = {
    "给代币": f"用法: 给代币 {_TARGET} <数量>，数量前加 - 表示删除，-全部 清零",
    "给世界币": f"用法: 给世界币 {_TARGET} <数量>，数量前加 - 表示删除，-全部 清零",
    "给体力": f"用法: 给体力 {_TARGET} <数量>，数量前加 - 表示删除，-全部 清零",
    "给经验": f"用法: 给经验 {_TARGET} <数量>，数量前加 - 表示删除，-全部 清零",
    "给保底": f"用法: 给保底 {_TARGET} <数量>，数量前加 - 表示删除，-全部 清零",
    "给爬塔": f"用法: 给爬塔 {_TARGET} <数量>",
    "给物品": f"用法: 给物品 {_TARGET} <物品名或编号> [数量]",
    "批量给物品": f"用法: 批量给物品 {_TARGET} <编号> <编号> ...",
    "删除物品": f"用法: 删除物品 {_TARGET} <物品名> [+强化] [数量或全部]",
    "删除装备": f"用法: 删除装备 {_TARGET} <部位>",
    "给道具": "用法: 给道具 <@/openid/全服> <名称> [数量]",
    "删除道具": f"用法: 删除道具 {_TARGET} <道具名> [数量或全部]",
    "生成兑换码": "用法: 生成兑换码 <名称> [数量]",
    "补签": f"用法: 补签 {_TARGET} [天数或全部]",
    "必遇": "用法: 必遇 <@或openid>\n必遇 关闭 <@或openid>",
    "节日福利": "用法: 节日福利 <物品名> <数量>\n节日福利 关闭",
    "给周卡": "用法: 给周卡 <@/openid/全服>",
    "给月卡": "用法: 给月卡 <@/openid/全服>",
    "给年卡": "用法: 给年卡 <@/openid/全服>",
    "定制宝石": "用法: 定制宝石 <@/openid> <宝石名> <功能> [功能] ...（功能不填数量）",
    "删除定制宝石": "用法: 删除定制宝石 <宝石名>",
    "创建定制宝石": "用法: 创建定制宝石 <宝石名> <功能> [功能] ...（先创建不发放，之后用 发放定制宝石）",
    "修改定制宝石": "用法: 修改定制宝石 <宝石名> <功能> [功能] ...（用新功能整体替换旧功能）",
    "发放定制宝石": "用法: 发放定制宝石 <@/openid> <宝石名>",
}


def _positive(text: str) -> bool:
    return text.isdigit() and int(text) > 0


def _gem_features(tokens: list[str]) -> tuple[str, list[str]]:
    """末尾连续的功能词是功能，前面是宝石名（名字里可以有空格）。"""
    features: list[str] = []
    while tokens and tokens[-1] in FEATURES:
        feature = FEATURES[tokens.pop()]
        if feature not in features:
            features.append(feature)
    return " ".join(tokens), features[::-1]


def _targets(name: str, tokens: list[str], mentions: list[str]) -> tuple[dict, list[str]]:
    """支持全服、艾特或直接传 openid。部分适配器的 openid 是纯数字。"""
    usage = ADMIN_USAGE[name]
    if any(t in ("全服", "所有人") for t in tokens):
        return {"targets": [], "all_players": True}, [t for t in tokens if t not in ("全服", "所有人")]
    targets, rest = list(mentions), []
    lone = name in ("补签", "必遇", "给周卡", "给月卡", "给年卡")  # 这些指令可以只写目标
    for index, token in enumerate(tokens):
        numeric_id = index == 0 and not mentions and token.isdigit() and (len(tokens) > 1 or lone)
        if _OPENID.match(token) or numeric_id:
            if token not in targets:
                targets.append(token)
        else:
            rest.append(token)
    if not targets:
        raise Usage(usage, quote=True)
    return {"targets": targets, "all_players": False}, rest


def _admin(command: Command, tokens: list[str], mentions: list[str]) -> Parsed:
    name = command.name
    usage = ADMIN_USAGE.get(name, "")
    if name == "用户列表":
        return Parsed("admin_users")
    if name == "生成兑换码":
        quantity = 1
        if tokens and tokens[-1].isdigit():
            quantity = int(tokens.pop())
        if not tokens or quantity <= 0:
            raise Usage(usage, quote=True)
        return Parsed("admin_action", body={"action": "redeem_code", "name": " ".join(tokens), "quantity": quantity})
    if name == "定制宝石列表":
        return Parsed("admin_action", body={"action": "gem_list"})
    if name in ("创建定制宝石", "修改定制宝石"):
        (gem, features) = _gem_features(list(tokens))
        if not gem or not features:
            raise Usage(usage, quote=True)
        action = "gem_create" if name == "创建定制宝石" else "gem_update"
        return Parsed("admin_action", body={"action": action, "name": gem, "features": features})
    if name == "删除定制宝石":
        if not tokens:
            raise Usage(usage, quote=True)
        return Parsed("admin_action", body={"action": "remove_gem", "name": " ".join(tokens)})
    if name == "节日福利":
        if tokens == ["关闭"]:
            return Parsed("admin_action", body={"action": "festival", "enabled": False})
        if len(tokens) < 2 or not _positive(tokens[-1]):
            raise Usage(usage)
        festival = " ".join(tokens[:-1])
        if festival == "小礼盒":
            raise Usage("节日福利不能掉落小礼盒")
        return Parsed("admin_action", body={"action": "festival", "name": festival, "quantity": int(tokens[-1])})
    if name == "必遇":
        if any(t in ("全服", "所有人") for t in tokens):
            raise Usage("请指定玩家，不支持全服")
        enabled = not (tokens and tokens[0] == "关闭")
        tokens = tokens if enabled else tokens[1:]
        try:
            target, rest = _targets(name, tokens, mentions)
        except Usage as exc:
            raise Usage(exc.message) from None
        if rest:
            raise Usage(usage)
        return Parsed("admin_action", body={**target, "action": "force", "enabled": enabled})
    target, rest = _targets(name, tokens, mentions)
    body = dict(target)
    resource = {"给代币": "coins", "给世界币": "world_coins", "给体力": "stamina", "给经验": "exp", "给保底": "pity"}
    if name in resource:
        if len(rest) != 1:
            raise Usage(usage, quote=True)
        token = rest[0]
        removing = token.startswith("-")
        token = token[1:] if removing else token
        if token in ("全部", "全"):
            if not removing:
                raise Usage("「全部」仅用于删除，请用 -全部 清零", quote=True)
            return Parsed("admin_action", body={**body, "action": resource[name], "remove_all": True})
        if not _positive(token):
            raise Usage("数量必须是正整数；删除时在数量前加 -，或用 -全部 清零", quote=True)
        return Parsed("admin_action", body={**body, "action": resource[name], "quantity": -int(token) if removing else int(token)})
    if name == "给爬塔":
        if len(rest) != 1:
            raise Usage(usage, quote=True)
        if not _positive(rest[0]):
            raise Usage("数量必须是正整数", quote=True)
        return Parsed("admin_action", body={**body, "action": "tower", "quantity": int(rest[0])})
    if name in ("给物品", "给道具"):
        if not rest:
            raise Usage(usage, quote=True)
        quantity = 1
        if rest[-1].isdigit() and (len(rest) >= 2 or name == "给道具"):
            quantity = int(rest[-1])
            rest = rest[:-1]
            if quantity <= 0:
                raise Usage("数量必须是正整数", quote=True)
        if not rest:
            raise Usage(usage, quote=True)
        return Parsed("admin_action", body={**body, "action": "item" if name == "给物品" else "prop",
                                            "name": " ".join(rest), "quantity": quantity})
    if name == "批量给物品":
        if not rest:
            raise Usage(usage, quote=True)
        if not all(t.isdigit() for t in rest):
            raise Usage("物品编号必须是非负整数", quote=True)
        return Parsed("admin_action", body={**body, "action": "items", "item_ids": [int(t) for t in rest]})
    if name in ("删除物品", "删除道具"):
        if not rest:
            raise Usage(usage, quote=True)
        quantity: int | None = 1
        if rest[-1] in ("全部", "全"):
            quantity, rest = None, rest[:-1]
        elif rest[-1].isdigit() and int(rest[-1]) > 0:
            quantity, rest = int(rest[-1]), rest[:-1]
        elif rest[-1].isdigit() and name == "删除道具":
            raise Usage("数量必须是正整数", quote=True)
        level = None
        if name == "删除物品" and rest and (match := _ENHANCE.match(rest[-1])):
            level, rest = int(match[1]), rest[:-1]
        if not rest:
            raise Usage(usage, quote=True)
        removal = {"quantity": None, "remove_all": True} if quantity is None else {"quantity": quantity}
        return Parsed("admin_action", body={**body, **removal, "name": " ".join(rest), "enhance_level": level,
                                            "action": "remove_item" if name == "删除物品" else "remove_prop"})
    if name == "删除装备":
        if len(rest) != 1:
            raise Usage(usage, quote=True)
        if rest[0] not in SLOTS:
            raise Usage("部位请用 武器 / 护甲 / 手镯 / 项链 / 宝石", quote=True)
        return Parsed("admin_action", body={**body, "action": "destroy_equipped", "slot": SLOTS[rest[0]]})
    if name == "补签":
        if len(rest) > 1:
            raise Usage(usage, quote=True)
        days = None
        if rest and rest[0] not in ("全部", "全"):
            if not _positive(rest[0]):
                raise Usage("数量必须是正整数或全部", quote=True)
            days = int(rest[0])
        return Parsed("admin_action", body={**body, "action": "makeup", "quantity": days})
    if name in ("给周卡", "给月卡", "给年卡"):
        if rest:
            raise Usage(usage, quote=True)
        return Parsed("admin_action", body={**body, "action": "card",
                                            "kind": {"给周卡": "week", "给月卡": "month", "给年卡": "year"}[name]})
    if name == "发放定制宝石":
        if len(body["targets"]) != 1 or body["all_players"] or not rest:
            raise Usage(usage, quote=True)
        return Parsed("admin_action", body={**body, "action": "gem_grant", "name": " ".join(rest)})
    if name == "定制宝石":
        if len(body["targets"]) != 1 or body["all_players"]:
            raise Usage(usage, quote=True)
        (gem, features) = _gem_features(rest)
        if not gem or not features:
            raise Usage(usage, quote=True)
        return Parsed("admin_action", body={**body, "action": "gem", "name": gem, "features": features})
    raise Usage(usage, quote=True)


def parse_command(raw: str, text: str = "", mentions: list[str] | None = None) -> Parsed:
    command = BY_NAME.get(raw)
    if command is None:
        raise GameError("invalid", "没有这个指令")
    name = command.name
    if raw.startswith(name) and raw != name and name in ("查看", "强化", "淬炼"):
        text = raw[len(name):] + " " + text
    tokens = text.strip().split()
    if name in ("战报详情", "帮助", "背包菜单", "超管菜单", "兑换码"):
        return Parsed({"战报详情": "battle_detail", "帮助": "help", "背包菜单": "bag_help", "超管菜单": "admin_help",
                       "兑换码": "redeem_help"}[name], query={"text": text.strip()})
    parsed = _admin(command, tokens, mentions or []) if command.admin else _player(name, tokens, text.strip(), raw)
    operation = BY_KEY[parsed.key]
    if operation.body:
        try:
            parsed.body = operation.body.model_validate(parsed.body).model_dump(mode='json')
        except ValidationError as exc:
            raise Usage(ADMIN_USAGE.get(name) or "参数不正确", quote=command.admin) from exc
    return parsed


def _index_qty(tokens: list[str], usage: str) -> tuple[int, int]:
    if len(tokens) not in (1, 2) or not _positive(tokens[0]):
        raise Usage(usage)
    if len(tokens) == 2 and not _positive(tokens[1]):
        raise Usage("数量必须是正整数")
    return int(tokens[0]), int(tokens[1]) if len(tokens) == 2 else 1


def _player(name: str, tokens: list[str], whole: str, raw: str) -> Parsed:
    simple = {"签到": "checkin", "面板": "panel", "个人信息": "profile", "背包": "bag", "整理背包": "sort",
              "仓库": "warehouse", "爬塔": "tower", "世界BOSS": "boss", "世界排行榜": "rank"}
    if name in simple:  # 旧版这些指令不看参数
        return Parsed(simple[name])
    if name == "爬塔选择":
        if not tokens:
            return Parsed("tower_pick", body={})
        if len(tokens) != 2 or not all(_positive(t) for t in tokens):
            raise Usage("用法: 爬塔选择 [副本编号 序号]\n不带参数查看待选装备，例如 爬塔选择 3 1")
        return Parsed("tower_pick", body={"dungeon_id": int(tokens[0]), "index": int(tokens[1])})
    if name == "市场":
        if tokens:
            raise Usage(MARKET_USAGE)
        return Parsed("market")
    if name == "查看":
        if len(tokens) != 1 or tokens[0] not in SLOTS:
            raise Usage("用法: 查看武器")
        return Parsed("equipped", path={"slot": SLOTS[tokens[0]]})
    if name == "卸下":
        if len(tokens) != 1 or tokens[0] not in SLOTS:
            raise Usage("用法: 卸下 <部位>\n部位: 武器/护甲/手镯/项链/宝石")
        return Parsed("unequip", body={"slot": SLOTS[tokens[0]]})
    if name == "强化":
        alias = raw != name
        if alias and len(tokens) > 2 or not alias and len(tokens) not in (1, 2) or not tokens or tokens[0] not in SLOTS:
            raise Usage(ENHANCE_USAGE)
        target = None
        if len(tokens) == 2:
            level = tokens[1].lstrip("+＋")
            if not level.isdigit():
                raise Usage(ENHANCE_USAGE)
            target = int(level)
        if tokens[0] == "宝石":
            raise Usage("宝石不可强化")
        return Parsed("enhance", body={"slot": SLOTS[tokens[0]], "target": target or None})
    if name == "淬炼":
        if len(tokens) != 1 or tokens[0] not in SLOTS:
            raise Usage(TEMPER_USAGE)
        if tokens[0] == "宝石":
            raise Usage("宝石不可淬炼")
        return Parsed("temper", body={"slot": SLOTS[tokens[0]]})
    if name == "装备详情":
        if not _positive(whole):
            raise Usage("用法: 装备详情 <序号>")
        return Parsed("bag_detail", path={"index": int(whole)})
    if name == "装备":
        if not whole.isdigit():
            raise Usage("用法: 装备 <背包序号>")
        if int(whole) == 0:
            raise Usage("背包没有第 0 格")
        return Parsed("equip", body={"index": int(whole)})
    if name == "背包扩容":
        if not _positive(whole):
            raise Usage("用法: 背包扩容 <背包序号>")
        return Parsed("expand", body={"index": int(whole)})
    if name in ("出售", "分解"):
        index, quantity = _index_qty(tokens, f"用法: {name} <背包序号> [数量]")
        return Parsed("sell" if name == "出售" else "decompose", body={"index": index, "quantity": quantity})
    if name == "批量出售":
        if not tokens or not all(_positive(t) for t in tokens):
            raise Usage("用法: 批量出售 <背包序号> <背包序号> ...")
        return Parsed("sell_many", body={"indices": [int(t) for t in tokens]})
    if name == "合成":
        if not whole:
            return Parsed("recipes")
        if not _positive(whole):
            raise Usage("用法: 合成\n合成 <编号>")
        return Parsed("craft", body={"recipe_id": int(whole)})
    if name == "使用":
        if not tokens:
            raise Usage("用法: 使用 <编号> [数量]")
        rest = whole.split(maxsplit=1)[1].strip() if len(tokens) > 1 else ""
        if rest.isdigit() and int(rest) <= 0:
            raise Usage("用法: 使用 <编号> [数量]")
        return Parsed("prop_use", body={"key": tokens[0], "argument": rest})
    if name == "道具合成":
        if not tokens:
            return Parsed("prop_recipes")
        quantity = 1
        if len(tokens) >= 2 and tokens[-1].isdigit():
            quantity, tokens = int(tokens[-1]), tokens[:-1]
        if quantity <= 0:
            raise Usage("用法: 道具合成 <产物名称> [数量]")
        return Parsed("prop_craft", body={"name": " ".join(tokens), "quantity": quantity})
    if name == "商城":
        kind = {"土罐": "box", "世界币": "world"}.get(tokens[0] if tokens else "")
        rest = tokens[1:]
        if kind is None or len(rest) > 2 or any(len(t) > 7 or not t.isdecimal() for t in rest):
            raise Usage(SHOP_USAGE)
        if not rest:
            return Parsed("shop", query={"kind": kind})
        index, quantity = _index_qty(rest, SHOP_USAGE)
        return Parsed("shop_buy", body={"kind": kind, "index": index, "quantity": quantity})
    if name == "兑换":
        if not whole or whole == "兑换" or whole.startswith("兑换码"):
            raise Usage("用法: 兑换 <兑换码>")
        return Parsed("redeem", body={"code": whole})
    if name in ("副本", "清扫", "副本图鉴"):
        if name == "副本" and not whole:
            return Parsed("dungeons")
        if not whole.isdecimal() or len(whole) > 19:
            if name == "清扫":
                raise Usage("用法: 清扫 <副本编号>，例如 清扫 4\n每次消耗 200 体力，发送「副本」查看编号")
            if name == "副本图鉴" and not whole:
                raise Usage("副本图鉴 <编号> 查看单副本的怪物与奖池")
            raise Usage("用法: 副本\n副本 <编号>" if name == "副本" else "用法: 副本图鉴 <编号>")
        dungeon_id = int(whole)
        if dungeon_id == 0:
            raise Usage("没有这个副本")
        key = {"副本": "dungeon", "清扫": "sweep", "副本图鉴": "dungeon_guide"}[name]
        return Parsed(key, path={"id": dungeon_id})
    if name == "详情":
        if len(tokens) != 1 or not _positive(tokens[0]):
            raise Usage("用法: 详情 <编号>")
        return Parsed("market_detail", path={"id": int(tokens[0])})
    if name == "上架":
        if len(tokens) == 2:
            if not _positive(tokens[0]):
                raise Usage("背包序号必须是正整数")
            if not _positive(tokens[1]):
                raise Usage("单价必须是正整数")
            index, quantity, price = int(tokens[0]), 1, int(tokens[1])
        elif len(tokens) == 3 and all(t.isdigit() for t in tokens):
            index, quantity, price = (int(t) for t in tokens)
            if min(index, quantity, price) <= 0:
                raise Usage("序号、数量和单价必须是正整数")
        else:
            raise Usage(MARKET_USAGE)
        return Parsed("listing", body={"index": index, "quantity": quantity, "unit_price": price})
    if name == "购买":
        if len(tokens) not in (1, 2) or not tokens[0].isdigit():
            raise Usage(MARKET_USAGE)
        if len(tokens) == 2 and not _positive(tokens[1]):
            raise Usage("数量必须是正整数")
        return Parsed("buy", path={"id": int(tokens[0])}, body={"quantity": int(tokens[1]) if len(tokens) == 2 else None})
    if name == "下架":
        if len(tokens) != 1 or not tokens[0].isdigit():
            raise Usage(MARKET_USAGE)
        return Parsed("cancel", path={"id": int(tokens[0])})
    raise Usage("没有这个指令")

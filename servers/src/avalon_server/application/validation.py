from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass
from dataclasses import asdict, is_dataclass
from typing import Any

from avalon_contracts.errors import GameError
from avalon_server.domains.common.constants import EQUIP_SLOT_LABELS


def checked(result: Any) -> Any:
    if hasattr(result, "ok") and (not result.ok):
        detail = asdict(result) if is_dataclass(result) else {}
        detail.pop("ok", None)
        code = detail.pop("error", None) or "invalid"
        raise GameError(code, **detail)
    return result


def positive(value: Any, default: int | None = None) -> int:
    try:
        number = int(value) if value is not None else default
    except (TypeError, ValueError):
        number = None
    if number is None or number <= 0:
        raise GameError("invalid")
    return number


def slot_of(value: str) -> str:
    if value not in EQUIP_SLOT_LABELS:
        raise GameError("bad_slot")
    return value


async def error_limits(players: Any, code: str, openid: str) -> dict[str, int]:
    """出错时附带的上限数值，机器人照旧版文字显示（例如背包种类上限、堆叠上限）。"""
    if code == "kinds_full":
        return {"max_kinds": await players.max_item_kinds(openid)}
    if code == "stamina_full":
        player = await players.state.get_player(openid)
        return {"stamina_cap": players.tuning.stamina_cap(player.level)} if player else {}
    names = {
        "stack_full": ("max_stack", "max_stack"),
        "week_full": ("list_limit", "market_list_limit"),
        "no_stamina": ("extra_stamina", "tower_extra_stamina"),
    }
    if code in names:
        field, setting = names[code]
        return {field: players.tuning.value(setting)}
    return {}

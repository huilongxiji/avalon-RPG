from __future__ import annotations

import string

from avalon_server.domains.common.constants import EQUIP_SLOT_KEYS, EQUIP_SLOT_LABELS
from avalon_server.infrastructure.models.game import Equipped

Row = tuple[str, int, int, int]
_SLOT_ORDER = {key: idx for (idx, key) in enumerate(EQUIP_SLOT_LABELS)}
FRAGMENT_NAME = "礼盒碎片"
GIFT_BOX_NAME = "小礼盒"
_CODE_UPPER = string.ascii_uppercase
_CODE_LOWER = string.ascii_lowercase
_CODE_DIGIT = string.digits
_CODE_SPECIAL = "!@#$%&*+-_=?"
_CODE_ALPHABET = _CODE_UPPER + _CODE_LOWER + _CODE_DIGIT + _CODE_SPECIAL


def format_item_name(name: str, enhance: int = 0) -> str:
    if not name or name == "无":
        return name or "无"
    return name if enhance <= 0 else f"{name} +{enhance}"


def parse_equip_slot(text: str) -> str | None:
    name = text.strip()
    if name in EQUIP_SLOT_KEYS:
        return EQUIP_SLOT_KEYS[name]
    return name if name in EQUIP_SLOT_LABELS else None


def slot_label(slot: str) -> str:
    return EQUIP_SLOT_LABELS.get(slot, slot)


def _bad_count(value: object) -> bool:
    return not isinstance(value, int) or isinstance(value, bool) or value <= 0


def _clear(e: Equipped) -> None:
    (e.item_id, e.enhance, e.temper) = (None, 0, 0)


def _bad(q: object) -> bool:
    return not isinstance(q, int) or isinstance(q, bool) or q <= 0


def _opened(counts: dict[str, int]) -> str:
    return "、".join((f"{item}x{count}" for (item, count) in counts.items()))


def _redeem_code_text(digest: bytes) -> str:
    chars = [_CODE_ALPHABET[digest[i] % len(_CODE_ALPHABET)] for i in range(15)]
    for index, pool in enumerate((_CODE_UPPER, _CODE_LOWER, _CODE_DIGIT, _CODE_SPECIAL)):
        chars[index] = pool[digest[index] % len(pool)]
    for index in range(15):
        swap = digest[index % len(digest)] % 15
        (chars[index], chars[swap]) = (chars[swap], chars[index])
    return "".join(chars)


def _bad_cost(c: object) -> bool:
    return not isinstance(c, int) or isinstance(c, bool) or c <= 0

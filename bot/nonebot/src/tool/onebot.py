"""OneBot V11 兼容层：不同 OneBot 实现的差异都收在这里，插件只调用这里的函数。

扩展能力（goqbot 等官方机器人桥接提供）：事件里的 user_openid、get_openid、按钮回调通知与
put_interaction、markdown 消息段。标准 OneBot V11 实现没有这些时，按 .env 配置退回 QQ 号和纯文本。
"""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import quote

from nonebot import get_driver, get_plugin_config
from nonebot.adapters import Event
from nonebot.adapters.onebot.v11 import Bot, MessageEvent, MessageSegment
from nonebot.matcher import Matcher

from .config import Config
from .markdown import AtUser, build_buttons_json

log = logging.getLogger("tool.onebot")


class IdentityError(RuntimeError):
    """事件里取不到玩家身份。"""


def config() -> Config:
    return get_plugin_config(Config)


def send_mode() -> str:
    return "text" if config().game_send_mode == "text" else "markdown"


# ---------------------------------------------------------------- 事件字段


def field(event: object, name: str) -> Any:
    """读事件字段，包括 OneBot 实现附加的非标准字段。"""
    value = getattr(event, name, None)
    if value not in (None, ""):
        return value
    extra = getattr(event, "__dict__", {}) or {}
    if extra.get(name) not in (None, ""):
        return extra[name]
    dump = getattr(event, "model_dump", None) or getattr(event, "dict", None)
    if callable(dump):
        data = dump()
        if isinstance(data, dict) and data.get(name) not in (None, ""):
            return data[name]
    return None


def is_private(event: Event) -> bool:
    return getattr(event, "message_type", "") == "private" or not field(event, "group_id")


def session(event: Event) -> str:
    group = field(event, "group_id")
    return f"group_{group}" if group else "private"


# ---------------------------------------------------------------- 玩家身份


def player_id(event: Event) -> str:
    """按 ONEBOT_PLAYER_ID 选择显示标识。后端发言者由 api_player_id 单独提取。"""
    mode = config().onebot_player_id
    openid = field(event, "user_openid") or field(event, "group_member_openid")
    if openid and mode != "user_id":
        return str(openid)
    if mode == "openid":
        raise IdentityError("事件缺少 user_openid，请检查 OneBot 实现，或把 ONEBOT_PLAYER_ID 改为 auto / user_id")
    user_id = field(event, "user_id")
    if not user_id:
        raise IdentityError("事件缺少玩家身份")
    return str(user_id)


def has_openid(event: Event) -> bool:
    return config().onebot_player_id != "user_id" and bool(field(event, "user_openid") or field(event, "group_member_openid"))


async def mentioned_players(bot: Bot, event: MessageEvent) -> list[str] | None:
    """被艾特玩家的身份（不含 @全体 和机器人自己）。没有艾特任何人时返回 None；换不出身份的人不在列表里。"""
    found: list[str] = []
    mentioned = False
    for seg in event.get_message():
        qq = str(seg.data.get("qq") or "") if seg.type == "at" else ""
        if qq in ("", "all") or qq == str(event.self_id):
            continue
        mentioned = True
        player = qq if not has_openid(event) else await _openid_of(bot, qq)
        if player and player not in found:
            found.append(player)
    return found if mentioned else None


async def _openid_of(bot: Bot, qq: str) -> str | None:
    if not config().onebot_openid_lookup or not qq.isdigit():
        return None
    try:
        ret = await bot.call_api("get_openid", user_id=int(qq))
    except Exception as exc:  # 实现不支持或调用失败
        log.warning("get_openid 失败：%s", exc)
        return None
    return (ret.get("user_openid") or None) if isinstance(ret, dict) else None


# ---------------------------------------------------------------- 指令前缀


def command_prefix() -> str:
    starts = get_driver().config.command_start
    prefixes = sorted((item for item in starts if item), key=lambda s: (s != "/", len(s), s))
    return prefixes[0] if prefixes else ""


def command_text(name: str, *, blank: bool = False) -> str:
    text = f"{command_prefix()}{name.strip()}"
    return f"{text} " if blank else text


def strip_prefix(text: str) -> str:
    for prefix in sorted(get_driver().config.command_start, key=len, reverse=True):
        if prefix and text.startswith(prefix):
            return text[len(prefix):]
    return text


# ---------------------------------------------------------------- 按钮回调


def interaction_enabled() -> bool:
    return config().onebot_interaction and send_mode() == "markdown"


def is_interaction(event: Event) -> bool:
    return getattr(event, "notice_type", "") == "interaction"


def button_data(event: Event) -> str:
    return str(field(event, "button_data") or "")


def interaction_id(event: Event) -> str | None:
    value = field(event, "interaction_id")
    return str(value) if value is not None else None


async def ack(bot: Bot, event: Event) -> None:
    """回执按钮点击，否则客户端会一直转圈。"""
    interaction = interaction_id(event)
    if not interaction or not config().onebot_interaction:
        return
    try:
        await bot.call_api("put_interaction", interaction_id=interaction, code=0)
    except Exception:
        log.warning("按钮回执失败", exc_info=True)


# ---------------------------------------------------------------- 发送


def header(event: Event, player: str) -> str:
    """群聊 Markdown 正文前的「头像 | 艾特」；私聊、没有 openid 时为空。"""
    if is_private(event) or not has_openid(event):
        return ""
    appid = config().qq_bot_appid.strip()
    avatar = f"![用户头像 #20px #20px](https://q.qlogo.cn/qqapp/{appid}/{quote(player, safe='')}/640) | " if appid else ""
    return f"{avatar}{AtUser.of(player)}\n"


async def button(label: str, data: str, *, owner: str, private: bool, callback: bool = False) -> dict:
    """群聊按钮只有本人能点，私聊所有人可点。callback=True 为回调按钮，否则点了发送指令。"""
    return await build_buttons_json(data, label, action_type=1 if callback else 2,
                                    permission_type=2 if private else 0, specify_user_ids=[owner])


async def send_image(matcher: Matcher, event: Event, data) -> None:
    message = MessageSegment.image(data)
    if getattr(event, "message_id", None):
        message = MessageSegment.reply(event.message_id) + message
    await matcher.finish(message)


async def send_text(matcher: Matcher, pages: list[str]) -> None:
    for page in pages[:-1]:
        await matcher.send(page)
    await matcher.finish(pages[-1])


async def send_markdown(matcher: Matcher, event: Event, pages: list[str], *, keyboard: dict | None = None) -> None:
    """逐页发送 Markdown，按钮放在最后一页。"""
    from .markdown.segment import MessageSegmentPlus

    private = is_private(event)
    for index, page in enumerate(pages):
        last = index == len(pages) - 1
        message = MessageSegmentPlus.markdown(page, private=private, keyboard=keyboard if last else None)
        if last:
            await matcher.finish(message)
        await matcher.send(message)

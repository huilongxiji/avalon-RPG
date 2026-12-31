"""指令依赖：调用者身份、实际触发的指令名和参数。只读事件，不调用后端。"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Annotated

from nonebot.adapters import Event
from nonebot.adapters.onebot.v11 import Bot, Message, MessageEvent, MessageSegment
from nonebot.matcher import Matcher
from nonebot.params import Command, CommandArg, Depends

from tool import onebot

from .commands import BY_NAME


@dataclass(frozen=True)
class Caller:
    openid: str       # 可信事件优先使用 user_openid，缺失时使用 user_id
    request_id: str   # 同一条消息重复投递时相同，后端据此只执行一次
    session: str
    prefix: str


def api_player_id(event: Event) -> str:
    """API 的调用者始终取自发送者事件，不接受指令参数或显示模式覆盖。"""
    player = onebot.field(event, "user_openid") or onebot.field(event, "user_id")
    if not player:
        raise onebot.IdentityError("事件缺少玩家身份")
    return str(player)


async def get_caller(event: MessageEvent, matcher: Matcher) -> Caller:
    try:
        player = api_player_id(event)
    except onebot.IdentityError as exc:
        await matcher.finish(str(exc))
    event_id = f'{event.self_id}:{event.get_session_id()}:{event.message_id}'
    return Caller(player, hashlib.sha256(event_id.encode()).hexdigest(),
                  onebot.session(event), onebot.command_prefix())


CurrentCaller = Annotated[Caller, Depends(get_caller)]


@dataclass(frozen=True)
class GameCall:
    caller: Caller
    command: str
    arguments: str
    mentions: list[str] | None


async def get_game_call(bot: Bot, event: MessageEvent, matcher: Matcher, caller: CurrentCaller,
                        command: Annotated[tuple[str, ...], Command()],
                        args: Annotated[Message, CommandArg()]) -> GameCall:
    # Command() 已去掉前缀，并保留实际触发的别名（例如“强化武器”）。
    raw = command[0]
    definition = BY_NAME[raw]
    mentions = await onebot.mentioned_players(bot, event) if definition.admin else []
    if definition.admin and mentions == []:
        # 旧版写法：拿不到被艾特玩家的 openid
        tip = '无法得到 openid'
        await matcher.finish(tip if definition.name == '必遇' else MessageSegment.reply(event.message_id) + tip)
    text = args.extract_plain_text()
    if definition.admin and any(s.type == 'at' and str(s.data.get('qq')) == 'all' for s in event.message):
        text = '全服 ' + text
    return GameCall(caller, raw, text, mentions)

"""按指令表注册响应器，管理员权限由后端账号角色确定，另有战报按钮回调。"""

from __future__ import annotations

from typing import Annotated

from nonebot import on_command, on_notice
from nonebot.adapters.onebot.v11 import MessageEvent
from nonebot.matcher import Matcher
from nonebot.params import Depends

from .commands import COMMANDS
from .dependencies import GameCall, get_game_call
from .handlers import battle_click, handle_battle_click, handle_command, handle_register


async def _handle(event: MessageEvent, matcher: Matcher,
                  call: Annotated[GameCall, Depends(get_game_call)]) -> None:
    await handle_command(event, matcher, call)


register = on_command("注册", priority=10, block=True, handlers=[handle_register])

MATCHERS = {}
for _command in COMMANDS:
    MATCHERS[_command.name] = on_command(
        _command.name, aliases=set(_command.aliases) or None,
        priority=10, block=True, state={'avalon_feature': _command.group, 'avalon_command': _command.name},
        handlers=[_handle],
    )

report_click = on_notice(rule=battle_click, priority=10, block=True, handlers=[handle_battle_click])

"""统一处理：身份 → 指令流程（调用 SDK）→ 按 OneBot 能力发送；以及「查看详情」按钮的回调。"""

from __future__ import annotations

import asyncio
import logging
from collections import OrderedDict

from nonebot.adapters import Event
from nonebot.adapters.onebot.v11 import Bot, MessageEvent, MessageSegment, NoticeEvent
from nonebot.matcher import Matcher

from sdk import ApiError
from tool import onebot
from tool.markdown import build_buttons_json, paginate, plain_text

from .dependencies import CurrentCaller, GameCall, api_player_id
from .flows import client, run_command, show_detail
from .reply import Reply, text

log = logging.getLogger('plugins.game')
_seen: OrderedDict[str, None] = OrderedDict()   # 处理过的按钮回调，同一次点击只回复一次


async def _keyboard(reply: Reply) -> dict | None:
    rows = []
    callback = onebot.interaction_enabled()
    for row in reply.rows:
        buttons = []
        for b in row:
            action, data = b.action, b.data
            if action == 1 and not callback:  # 接入端不支持按钮回调时，改成点了发送指令
                action, data = 2, onebot.command_text(data)
            buttons.append(await build_buttons_json(data, b.label, action_type=action, permission_type=b.permission,
                                                    specify_user_ids=list(b.users) or None))
        rows.append({'buttons': buttons})
    return {'content': {'rows': rows}} if rows else None


async def send_reply(matcher: Matcher, event: Event, reply: Reply, player: str) -> None:
    if reply.silent:
        await matcher.finish()
    text_mode = onebot.send_mode() == 'text'
    if reply.image_help and not text_mode:
        from tool.image import FontNotFoundError

        from .views.help import render_help

        try:
            buffer = await asyncio.to_thread(render_help, superuser=reply.superuser, prefix=reply.prefix)
        except (FontNotFoundError, OSError, ValueError):
            log.warning('帮助制图失败，回退文字', exc_info=True)
        else:
            await onebot.send_image(matcher, event, buffer)
            return
        await onebot.send_text(matcher, paginate(reply.text))
        return
    if not reply.markdown or text_mode:
        content = plain_text(reply.text) if reply.markdown else reply.text
        if text_mode and reply.markdown:
            commands = [b.data for row in reply.rows for b in row if b.action == 2 and b.data.strip()]
            if commands and reply.text == '### 快捷指令':
                content += '\n' + '\n'.join(commands)
        message_id = getattr(event, 'message_id', None)
        if reply.quote and message_id:
            await matcher.finish(MessageSegment.reply(message_id) + MessageSegment.text(content))
        await onebot.send_text(matcher, paginate(content))
        return
    head = onebot.header(event, player) if reply.header else ''
    pages = [head + page for page in paginate(reply.text)]
    await onebot.send_markdown(matcher, event, pages, keyboard=await _keyboard(reply))


async def handle_register(event: MessageEvent, matcher: Matcher, caller: CurrentCaller) -> None:
    try:
        await client().register(caller.openid, str(event.user_id))
        reply = text("注册成功。发送「签到」创建角色，发送「帮助」查看指令。")
    except ApiError as exc:
        reply = text(exc.message)
    await send_reply(matcher, event, reply, caller.openid)


async def handle_command(event: MessageEvent, matcher: Matcher, call: GameCall) -> None:
    caller = call.caller
    try:
        user = await client().me(caller.openid, str(event.user_id))
        sender = event.sender
        group = getattr(event, 'group_id', None)
        await client().player(caller.openid, request_id=caller.request_id + ':profile').role.sync_profile(
            user_id=event.get_user_id(), name=str(sender.card or sender.nickname or '')[:128],
            group_id=group if isinstance(group, int) and group > 0 else None)
        reply = await run_command(call.command, call.arguments, openid=caller.openid, superuser=user['role'] == 'admin',
                                  request_id=caller.request_id, session=caller.session, mentions=call.mentions,
                                  prefix=caller.prefix)
    except ApiError as exc:
        reply = text(exc.message)
    await send_reply(matcher, event, reply, caller.openid)


def battle_click(event: NoticeEvent) -> bool:
    return onebot.is_interaction(event) and onebot.button_data(event) == '战报详情'


async def handle_battle_click(bot: Bot, event: NoticeEvent, matcher: Matcher) -> None:
    try:
        player = api_player_id(event)
    except onebot.IdentityError:
        return
    interaction = onebot.interaction_id(event)
    if interaction:
        if interaction in _seen:
            return
        _seen[interaction] = None
        while len(_seen) > 1000:
            _seen.popitem(last=False)
        await onebot.ack(bot, event)
    try:
        user_id = onebot.field(event, "user_id")
        await client().me(player, str(user_id) if user_id else None)
    except ApiError:
        return
    await send_reply(matcher, event, show_detail(player, click=True, prefix=onebot.command_prefix()), player)

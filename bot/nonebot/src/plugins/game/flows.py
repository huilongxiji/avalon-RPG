"""指令流程（不依赖 NoneBot，可脱离聊天回放）：同一玩家串行、同一事件只处理一次、
强化/爬塔二次确认、战报详情缓存；调用后端只经过 SDK。消息写法与旧版官机一致。"""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from contextlib import asynccontextmanager

from sdk import ApiError as GameError
from sdk import AvalonClient
from tool.markdown import BlueLink

from .commands import BY_NAME, Usage, parse_command
from .reply import SILENT, Button, Reply, card, facts, text
from .views.game import SLOT_LABELS, Ctx, dungeon_detail, error, item_name, render, sweep_detail, tower_detail
from .views.help import format_help

_pending: OrderedDict[tuple, tuple] = OrderedDict()
_details: OrderedDict[str, list[str]] = OrderedDict()   # 玩家最近一次副本、清扫或爬塔的战报
_skip: set[str] = set()                           # 点过「查看详情」后，紧跟的一条「战报详情」文字不再重复回复
_responses: OrderedDict[tuple, tuple] = OrderedDict()
_inflight: dict[tuple, tuple] = {}
_player_locks: dict[str, list] = {}
_LIMIT = 1000
_CONFIRM_SECONDS = 60
_client: AvalonClient | None = None

# 旧版「背包菜单」「超管菜单」的链接：(显示文字, 指令)；指令以空格结尾的点了只填入输入框
BAG_MENU = (("背包", "背包"), ("查看", "查看"), ("装备详情", "装备详情 "), ("装备", "装备 "), ("卸下", "卸下 "),
            ("强化", "强化"), ("出售", "出售 "), ("批量出售", "批量出售 "), ("分解", "分解 "),
            ("背包扩容", "背包扩容 "), ("合成", "合成 "))
ADMIN_MENU = (("给物品", "给物品 "), ("批量给物品", "批量给物品 "), ("给代币", "给代币 "), ("给体力", "给体力 "),
              ("给经验", "给经验 "), ("给保底", "给保底 "), ("给世界币", "给世界币 "), ("删除物品", "删除物品 "),
              ("删除装备", "删除装备 "), ("补签", "补签 "), ("节日福利", "节日福利 "), ("必遇", "必遇 "),
              ("用户列表", "用户列表"), ("给道具", "给道具 "), ("生成兑换码", "生成兑换码 "), ("给周卡", "给周卡 "),
              ("给月卡", "给月卡 "), ("给年卡", "给年卡 "), ("定制宝石", "定制宝石 "))


def use_client(value: AvalonClient | None) -> None:
    """插件启动时设置后端客户端；测试可以换成连到假后端的客户端。"""
    global _client
    _client = value


def client() -> AvalonClient:
    if _client is None:
        raise GameError('unavailable', '游戏服务未配置')
    return _client


async def close_client() -> None:
    if _client is not None:
        await _client.close()
    use_client(None)


def _store(cache: OrderedDict, key, value):
    cache.pop(key, None)
    cache[key] = value
    while len(cache) > _LIMIT:
        cache.popitem(last=False)


@asynccontextmanager
async def _player_lock(openid: str):
    entry = _player_locks.setdefault(openid, [asyncio.Lock(), 0])
    entry[1] += 1
    try:
        async with entry[0]:
            yield
    finally:
        entry[1] -= 1
        if not entry[1]:
            _player_locks.pop(openid, None)


async def invalidate_report(openid: str) -> None:
    async with _player_lock(openid):
        _details.pop(openid, None)
        _skip.discard(openid)


def show_detail(openid: str, *, click: bool, page: str = '', prefix: str = '') -> Reply:
    """旧版战报详情：点按钮后记一下，紧跟着收到的同名文字指令不再重复发送。
    清扫按主战分页，爬塔按副本分页，默认显示最后一页。"""
    if click:
        _skip.add(openid)
    elif openid in _skip:
        _skip.discard(openid)
        if not page:
            return SILENT
    pages = _details.get(openid)
    if not pages:
        return text('没有可查看的战报')
    if page and (not page.isdecimal() or len(page) > 19):
        return text(f'用法: {prefix}战报详情 [页码]')
    number = int(page) if page else len(pages)
    if not 1 <= number <= len(pages):
        return text(f'没有第 {number} 页，这份战报共 {len(pages)} 页')
    if len(pages) == 1:
        return card(pages[0])
    return card(f'{pages[number - 1]}\n\n> 第 {number}/{len(pages)} 页，发送「{prefix}战报详情 页码」查看其他页')


def _menu(title: str, items: tuple[tuple[str, str], ...], prefix: str) -> Reply:
    lines = [f'### {title}', '', *[f'> {BlueLink.fill(prefix + command, label=label)}' for label, command in items]]
    return card('\n'.join(lines), header=False)


def quick_buttons(prefix: str, superuser: bool) -> Reply:
    rows = ((Button('签到', prefix + '签到'), Button('面板', prefix + '面板')),
            (Button('背包', prefix + '背包菜单'), Button('市场', prefix + '市场'), Button('副本', prefix + '副本')))
    if superuser:
        rows += ((Button('超管', prefix + '超管菜单'),),)
    return card('### 快捷指令', *rows, header=False)


async def run_command(raw: str, text_: str, *, openid: str, superuser: bool = False,
                      request_id: str | None = None, session: str = '', mentions: list[str] | None = None,
                      prefix: str = '') -> Reply:
    """同一 OneBot 事件只处理一次，重发确认消息不能充当玩家的第二次确认。"""
    kwargs = dict(openid=openid, superuser=superuser, request_id=request_id, session=session, mentions=mentions,
                  prefix=prefix)

    async def serialized():
        async with _player_lock(openid):
            return await _run_command(raw, text_, **kwargs)
    if not request_id:
        return await serialized()
    key = (openid, request_id)
    fingerprint = (raw, text_, session, superuser, tuple(mentions or ()))
    previous = _responses.get(key)
    if previous and time.monotonic() - previous[0] < 3600:
        return previous[2] if previous[1] == fingerprint else text('同一个请求编号不能用于不同操作')
    active = _inflight.get(key)
    if active:
        if active[0] != fingerprint:
            return text('同一个请求编号不能用于不同操作')
        return await asyncio.shield(active[1])

    async def execute():
        try:
            reply = await serialized()
            _store(_responses, key, (time.monotonic(), fingerprint, reply))
            return reply
        finally:
            _inflight.pop(key, None)

    task = asyncio.create_task(execute())
    _inflight[key] = (fingerprint, task)
    task.add_done_callback(lambda done: None if done.cancelled() else done.exception())
    return await asyncio.shield(task)


async def _run_command(raw: str, text_: str, *, openid: str, superuser: bool = False,
                       request_id: str | None = None, session: str = '', mentions: list[str] | None = None,
                       prefix: str = '') -> Reply:
    command = BY_NAME.get(raw)
    if command is None:
        return SILENT
    if command.admin and not superuser:
        return SILENT
    try:
        parsed = parse_command(raw, text_, mentions)
    except Usage as exc:
        return text(exc.message, quote=exc.quote)
    if parsed.key == 'battle_detail':
        return show_detail(openid, click=False, page=parsed.query['text'], prefix=prefix)
    if parsed.key == 'help':
        arg = parsed.query['text']
        if arg in ('?', '？'):
            return quick_buttons(prefix, superuser)
        if arg:
            return SILENT
        return Reply(format_help(superuser=superuser, prefix=prefix), image_help=True, superuser=superuser, prefix=prefix)
    if parsed.key == 'bag_help':
        return _menu('背包', BAG_MENU, prefix)
    if parsed.key == 'admin_help':
        return _menu('超管', ADMIN_MENU, prefix)
    if parsed.key == 'redeem_help':
        return text('用法: 兑换 <兑换码>')
    ctx = Ctx(body=parsed.body, path=parsed.path, query=parsed.query, prefix=prefix, openid=openid)
    # 二次确认：同一指令 60 秒内再发一次才执行（爬塔不看参数）
    pending_key = (openid, session, command.name, '' if parsed.key == 'tower' else text_.strip())
    pending = _pending.get(pending_key)
    if (pending and time.monotonic() - pending[0] < _CONFIRM_SECONDS and parsed.key in ('enhance', 'tower')
            and (not request_id or request_id != pending[2])):
        _pending.pop(pending_key, None)
        parsed.body['confirmed'] = True
        if parsed.key == 'enhance':
            parsed.body['expected_level'] = pending[1].get('level')
            parsed.body['expected_name'] = pending[1].get('name')
    query = {**parsed.query, **({'with_rules': 'true'} if parsed.key in ('market', 'rank') else {})}
    try:
        data = await client().call(parsed.key, player_id=openid, request_id=request_id,
                                   path=parsed.path, body=parsed.body or None, query=query)
    except GameError as exc:
        if exc.code == 'confirm':
            _store(_pending, pending_key, (time.monotonic(), exc.detail, request_id))
            d = exc.detail
            if parsed.key == 'enhance':
                slot = SLOT_LABELS.get(d.get('slot') or parsed.body.get('slot'), '')
                return facts('强化确认', [f'{slot}：**{item_name(d.get("name", ""), d.get("level", 0))}**',
                                          f'成功率：**{float(d.get("chance", 0)):.0%}**', f'消耗：**{d.get("cost", 0)}** 代币',
                                          '再次发送相同指令开始强化'])
            return facts('爬塔确认', [f'今日已用 **{d.get("used", 0)}** 次',
                                      f'额外进入消耗 **{d.get("cost", 0)}** 体力，当前 **{d.get("stamina", 0)}**',
                                      '再次发送相同指令开始爬塔'])
        return error(parsed.key, exc.code, exc.message, exc.detail, ctx)
    if parsed.key == 'sweep':
        pages = sweep_detail(data)
    elif parsed.key == 'tower':
        pages = tower_detail(data)
    elif parsed.key == 'dungeon' or parsed.key == 'prop_use' and data.get('battle'):
        pages = [dungeon_detail(data.get('battle') or data)]
    else:
        pages = None
    if pages:
        _skip.discard(openid)
        _store(_details, openid, pages)
    return render(parsed.key, data, ctx)

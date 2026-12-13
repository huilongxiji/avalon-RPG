"""系统状态（仅管理员）：检查 QQ → NoneBot → 后端 API 这条链路是否通。"""

from __future__ import annotations

from nonebot import get_plugin_config, on_command, require
from nonebot.adapters.onebot.v11 import MessageEvent
from nonebot.matcher import Matcher
from nonebot.permission import SUPERUSER
from nonebot.plugin import PluginMetadata

from sdk import ApiError, AvalonClient
from tool import onebot

require("game")
from plugins.game.config import Config  # noqa: E402
from plugins.game.flows import invalidate_report  # noqa: E402

__plugin_meta__ = PluginMetadata(
    name="系统状态",
    description="管理员查看新系统各服务是否正常",
    usage="/系统状态",
    type="application",
    supported_adapters={"~onebot.v11"},
)

status_cmd = on_command("系统状态", permission=SUPERUSER, priority=10, block=True)


@status_cmd.handle()
async def handle_status(matcher: Matcher, event: MessageEvent) -> None:
    try:
        await invalidate_report(onebot.player_id(event))
    except onebot.IdentityError:
        pass
    lines = ["新系统状态", "- bot 前端：正常"]
    config = get_plugin_config(Config)
    client = AvalonClient(config.avalon_api_url, config.avalon_api_token, timeout=10)
    try:
        data = await client.health()
    except ApiError as exc:
        lines.append(f"- API 后端：无法访问（{exc.message}）")
        await matcher.finish("\n".join(lines))
    finally:
        await client.close()
    health = data or {}
    dbs = health.get("databases", {})
    names = {"core": "核心库", "stats": "统计库", "sim": "模拟任务库"}
    db_text = "、".join(f"{names.get(k, k)}{'正常' if v else '异常'}" for k, v in dbs.items()) or "未知"
    rules = health.get("rules_version")
    lines.append(f"- 后端 API：{'正常' if health.get('ok') else '异常'}（数据库：{db_text}）")
    lines.append(f"- 当前规则版本：{rules if rules is not None else '尚未导入规则'}")
    await matcher.finish("\n".join(lines))

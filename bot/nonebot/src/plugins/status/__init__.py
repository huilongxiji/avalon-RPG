"""系统状态（仅管理员）：检查 QQ → NoneBot → 后端 API 这条链路是否通。"""

from __future__ import annotations

from nonebot import on_command, require
from nonebot.adapters.onebot.v11 import MessageEvent
from nonebot.matcher import Matcher
from nonebot.plugin import PluginMetadata

from sdk import ApiError
from tool import onebot

require("game")
from plugins.game.dependencies import api_player_id  # noqa: E402
from plugins.game.flows import client, invalidate_report  # noqa: E402

__plugin_meta__ = PluginMetadata(
    name="系统状态",
    description="管理员查看新系统各服务是否正常",
    usage="/系统状态",
    type="application",
    supported_adapters={"~onebot.v11"},
)

status_cmd = on_command("系统状态", priority=10, block=True)


@status_cmd.handle()
async def handle_status(matcher: Matcher, event: MessageEvent) -> None:
    lines = ["新系统状态", "- bot 前端：正常"]
    try:
        openid = api_player_id(event)
        user = await client().me(openid, str(event.user_id))
        if user["role"] != "admin":
            await matcher.finish("仅管理员可以查看系统状态。")
        await invalidate_report(openid)
        data = await client().health(openid)
    except (ApiError, onebot.IdentityError) as exc:
        await matcher.finish(str(exc))
        return
    health = data or {}
    dbs = health.get("databases", {})
    names = {"core": "核心库", "stats": "统计库", "sim": "模拟任务库"}
    db_text = "、".join(f"{names.get(k, k)}{'正常' if v else '异常'}" for k, v in dbs.items()) or "未知"
    rules = health.get("rules_version")
    lines.append(f"- 后端 API：{'正常' if health.get('ok') else '异常'}（数据库：{db_text}）")
    lines.append(f"- 当前规则版本：{rules if rules is not None else '尚未导入规则'}")
    await matcher.finish("\n".join(lines))

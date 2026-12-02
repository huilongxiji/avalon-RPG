"""NoneBot 健康检查及独立的 OneBot 连接诊断。

- /health          bot 前端本身是否在运行，供编排检查
- /health/onebot   OneBot 客户端是否已经连上（没连上返回 503），供手动诊断
"""

from __future__ import annotations

from datetime import datetime, timezone

from avalon_contracts.common import Health
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from nonebot import get_app, get_bots, get_driver
from nonebot.plugin import PluginMetadata

from ... import __version__
from ...api_client import close

__plugin_meta__ = PluginMetadata(
    name="健康检查",
    description="报告 NoneBot 运行状态，并提供独立的 OneBot 连接诊断",
    usage="无指令",
    type="application",
)

STARTED_AT = datetime.now(timezone.utc)
app: FastAPI = get_app()


@app.get("/health")
async def health() -> dict:
    bots = get_bots()
    return Health(
        service="bot", version=__version__, started_at=STARTED_AT,
        extra={"onebot_connected": len(bots), "bots": list(bots)},
    ).model_dump(mode="json")


@app.get("/health/onebot")
async def onebot() -> JSONResponse:
    bots = get_bots()
    body = {"connected": len(bots), "bots": list(bots)}
    return JSONResponse(status_code=200 if bots else 503, content=body)


@get_driver().on_shutdown
async def _close_api_client() -> None:
    await close()

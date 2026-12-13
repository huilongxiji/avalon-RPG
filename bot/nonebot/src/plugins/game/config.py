"""游戏插件配置（机器人 .env）：后端地址和机器人令牌。"""

from __future__ import annotations

from pydantic import BaseModel, field_validator


class Config(BaseModel):
    avalon_api_url: str = "http://127.0.0.1:7900"
    # 与后端 servers/.env 的 AVALON_BOT_TOKEN 一致
    avalon_api_token: str = ""

    @field_validator("avalon_api_url", "avalon_api_token", mode="before")
    @classmethod
    def _text(cls, value: object) -> str:
        # NoneBot 会把 .env 里的纯数字解析成整数
        return "" if value is None else str(value)

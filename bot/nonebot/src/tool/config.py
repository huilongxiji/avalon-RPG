"""消息与 OneBot 接入配置，全部来自机器人的 .env（字段名大写即环境变量名）。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, field_validator


class Config(BaseModel):
    # markdown：原生 Markdown + 按钮（需要 OneBot 实现支持 markdown 消息段）；text：纯文本
    game_send_mode: Literal["markdown", "text"] = "markdown"
    # 帮助菜单制图字体，留空用自带字体
    game_layout_font: str = ""
    # 玩家身份：auto 有 user_openid 用它，否则用 user_id（QQ 号）；也可强制 openid / user_id
    onebot_player_id: Literal["auto", "openid", "user_id"] = "auto"
    # OneBot 实现是否支持按钮回调通知（notice_type=interaction）和 put_interaction 回执
    onebot_interaction: bool = True
    # OneBot 实现是否支持 get_openid（把被艾特人的 QQ 号换成 openid）
    onebot_openid_lookup: bool = True
    # 官方机器人 AppID，用来显示群聊头像；留空不显示头像
    qq_bot_appid: str = ""

    @field_validator("qq_bot_appid", "game_layout_font", mode="before")
    @classmethod
    def _text(cls, value: object) -> str:
        # NoneBot 会把 .env 里的纯数字解析成整数
        return "" if value is None else str(value)

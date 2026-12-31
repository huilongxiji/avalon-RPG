"""游戏插件的后端地址。"""

from pydantic import BaseModel


class Config(BaseModel):
    avalon_api_url: str = "http://127.0.0.1:7900"

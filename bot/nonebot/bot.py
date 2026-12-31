"""QQ 机器人入口：在 bot/nonebot 目录运行 uv run bot.py。

接入任意 OneBot V11 实现（反向 WebSocket）；插件全部在 src/plugins，启动时逐个加载。
src/sdk（调用后端的 SDK）和 src/tool（消息工具）是功能包，由插件调用，不作为插件加载。
配置读取入口旁的 .env 文件；运行目录固定为项目根 data/nonebot；Python 缓存写入根 data/cache/python。
"""

import os
import pkgutil
import shutil
import sys
from pathlib import Path

BOT_DIR = Path(__file__).resolve().parent
SRC = BOT_DIR / "src"
PLUGINS = SRC / "plugins"
ROOT = BOT_DIR.parents[1]
RUNTIME_DIR = ROOT / "data" / "nonebot"
PYTHON_CACHE = ROOT / "data" / "cache" / "python"

# 在导入第三方和业务模块前归集字节码，并让自动重载的子进程沿用同一路径。
sys.pycache_prefix = str(PYTHON_CACHE)
os.environ["PYTHONPYCACHEPREFIX"] = str(PYTHON_CACHE)
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import nonebot  # noqa: E402
from nonebot.adapters.onebot.v11 import Adapter as OneBotV11Adapter  # noqa: E402
from nonebot.config import Env  # noqa: E402
from nonebot.drivers import HTTPServerSetup, WebSocketServerSetup  # noqa: E402


class VerifiedOneBot(OneBotV11Adapter):
    """只通过 WebSocket 收取事件。"""

    def setup_http_server(self, setup: HTTPServerSetup) -> None:
        return None

    def setup_websocket_server(self, setup: WebSocketServerSetup) -> None:
        if (self.onebot_config.onebot_access_token or "").strip():
            super().setup_websocket_server(setup)


environment = Env(_env_file=BOT_DIR / ".env").environment
env_file = BOT_DIR / f".env.{environment}"
example = BOT_DIR / f".env.{environment}.example"
if not env_file.is_file() and example.is_file():
    shutil.copyfile(example, env_file)
    print(f"已生成机器人配置 {env_file.relative_to(ROOT)}，请填写 OneBot 连接凭据和后端地址。")

# NoneBot 内部的 Env() 从工作目录查找 .env，因此显式传递选定环境。
os.environ["ENVIRONMENT"] = environment
RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
os.chdir(RUNTIME_DIR)
nonebot.init(_env_file=(BOT_DIR / ".env", env_file))

driver = nonebot.get_driver()
driver.register_adapter(VerifiedOneBot)
adapter_config = nonebot.get_adapter(VerifiedOneBot).onebot_config
if not (adapter_config.onebot_access_token or "").strip():
    nonebot.logger.warning("未配置 ONEBOT_ACCESS_TOKEN，反向 WebSocket 事件接收已关闭。")

# 运行目录不在机器人目录下，按模块名 plugins.<名称> 加载，插件 ID 为目录名（game、status…）
for plugin in sorted(info.name for info in pkgutil.iter_modules([str(PLUGINS)])):
    nonebot.load_plugin(f"plugins.{plugin}")

# 给 NoneBot 的自动重载（.env.dev 里写 FASTAPI_RELOAD=true）用
app = nonebot.get_asgi()

if __name__ == "__main__":
    nonebot.run()

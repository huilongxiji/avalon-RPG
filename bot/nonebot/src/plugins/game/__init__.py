"""阿瓦隆游戏插件：解析指令 → 内置 SDK 调用后端 → 排版 → 发送。不读数据库、不计算游戏数值。"""

from nonebot import get_driver, get_plugin_config
from nonebot.plugin import PluginMetadata

from sdk import AvalonClient

from . import flows
from .config import Config

__plugin_meta__ = PluginMetadata(
    name='阿瓦隆游戏',
    description='角色、背包装备、道具、交易、战斗、帮助与管理指令',
    usage='发送 /帮助 查看全部指令；战斗后通过 /战报详情 [页码] 查看当前战报',
    type='application',
    config=Config,
    supported_adapters={'~onebot.v11'},
)

driver = get_driver()


@driver.on_startup
async def _open_client() -> None:
    config = get_plugin_config(Config)
    flows.use_client(AvalonClient(config.avalon_api_url, config.avalon_api_token))


driver.on_shutdown(flows.close_client)


from . import matchers  # noqa: E402,F401 -- 导入即注册全部响应器

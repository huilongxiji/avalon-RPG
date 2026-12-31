# 玩家 API 与指令对照

本表列出 [共享契约](../src/avalon_contracts/api/game.py) 中的 46 个游戏 HTTP 操作及 NoneBot 指令。首次注册、账号、商城管理和模拟接口另见 [API 协议](API协议.md)。此处说明代码入口，不代表已完成真实 QQ 收发验收。

## 调用约定

- 玩家先发送 `/注册`。Bot 从经核验的 OneBot 事件取 `user_openid`，缺失时才取 `user_id`，不接受聊天参数或显示模式覆盖调用者。注册体含 `openid` 和字符串 `user_id`，成功后读取 `data.user`。新玩家发送 `/签到` 创建角色。
- 后端调用只发一条 `Authorization: Bearer {{botToken}}` 身份头。Bot 以事件中的玩家编号作为 `botToken`，遇到中文或空格等字符时按 UTF-8 进行百分号编码。**只有经配置的可信直连来源才能传递事件身份。** 编号本身不能证明身份。配置及已有账号绑定见 [账号管理](网站账号管理.md)。
- 下表路径统一加 `/api/v1`。普通玩家接口只允许操作账号绑定的本人角色。管理员指令要求后端确认该账号为 `admin`，只有相应管理接口可以指定其他玩家。OneBot 本地超级用户名单不授予后端权限。
- 写操作可携带 `Idempotency-Key`。同一操作重试时复用编号，使用相同编号更换参数将返回 409。价格、伤害、奖励均由后端领域对象计算。
- 返回统一 `ApiResponse`。请求模型禁止额外字段，响应类型见共享契约；仓库格子、背包序号和商城购买编号从 1 起，规则道具及装备 ID 允许 0。
- `rank` 支持 `day=YYYY-MM-DD`、`limit`（最多 100）；强化预览使用 `slot`。强化二次确认检查装备名称和等级；聊天消息重发不充当确认。

## 全部玩家、管理和机器人 API

| 操作键 | 方法和路径 | 用途 | 机器人调用／未调用原因 |
| --- | --- | --- | --- |
| `panel` | `GET /players/{openid}` | 玩家面板 | 已使用：面板 |
| `profile` | `GET /players/{openid}/profile` | 个人信息 | 已使用：个人信息 |
| `profile_sync` | `POST /players/{openid}/profile` | 同步账号和群 | 已使用：每条游戏指令自动同步账号/群 |
| `checkin` | `POST /players/{openid}/checkin` | 签到及卡片奖励 | 已使用：签到 |
| `makeup` | `POST /players/{openid}/checkin/makeup` | 管理员补签 | 未直接使用：已实现，机器人补签统一走 admin_action（action=makeup） |
| `bag` | `GET /players/{openid}/bag` | 背包 | 已使用：背包 |
| `bag_detail` | `GET /players/{openid}/bag/{index}` | 背包装备详情 | 已使用：装备详情 |
| `equipped` | `GET /players/{openid}/equipped/{slot}` | 已穿装备详情 | 已使用：查看 |
| `sort` | `POST /players/{openid}/bag/sort` | 整理背包 | 已使用：整理背包 |
| `equip` | `POST /players/{openid}/equip` | 穿戴 | 已使用：装备 |
| `unequip` | `POST /players/{openid}/unequip` | 卸下 | 已使用：卸下 |
| `enhance_preview` | `GET /players/{openid}/enhance/preview` | 强化预览 | 未直接使用：已实现，机器人使用强化接口返回的 confirm 预览 |
| `enhance` | `POST /players/{openid}/enhance` | 强化 | 已使用：强化 |
| `temper` | `POST /players/{openid}/temper` | 淬炼 | 已使用：淬炼 |
| `sell` | `POST /players/{openid}/sell` | 出售 | 已使用：出售 |
| `sell_many` | `POST /players/{openid}/sell/batch` | 批量出售 | 已使用：批量出售 |
| `decompose` | `POST /players/{openid}/decompose` | 分解 | 已使用：分解 |
| `craft` | `POST /players/{openid}/craft` | 装备合成 | 已使用：合成 |
| `expand` | `POST /players/{openid}/expand` | 背包扩容 | 已使用：背包扩容 |
| `warehouse` | `GET /players/{openid}/warehouse` | 道具仓库 | 已使用：仓库 |
| `prop_use` | `POST /players/{openid}/props/use` | 使用道具及跨界挑战 | 已使用：使用 |
| `prop_craft` | `POST /players/{openid}/props/craft` | 道具合成 | 已使用：道具合成 |
| `redeem` | `POST /players/{openid}/props/redeem` | 兑换码 | 已使用：兑换 |
| `shop_buy` | `POST /players/{openid}/shop/buy` | 购买前查询当前商品编号、价格和库存。世界币 3 号为永久副本经验加成，购买限制以当前规则为准 | 已使用：商城 |
| `dungeon` | `POST /players/{openid}/dungeons/{id}/challenge` | 副本挑战 | 已使用：副本 |
| `sweep` | `POST /players/{openid}/dungeons/{id}/sweep` | [副本清扫](API协议.md#副本清扫)，提交 `{}`，一次消耗 200 体力并完成 4 场首领主战 | 已使用：清扫、副本清扫 |
| `tower_status` | `GET /players/{openid}/tower` | 爬塔次数和费用 | 未直接使用：已实现，机器人使用爬塔接口返回的状态/确认 |
| `tower` | `POST /players/{openid}/tower` | 爬塔（掉率在最终掉率上独立乘以 drop_keep，默认 50%；每个副本掉多件装备时记为待选；免费次数用完后花体力继续，不限次数） | 已使用：爬塔 |
| `tower_pick` | `POST /players/{openid}/tower/pick` | 爬塔选装备：请求体都不填列出待选；填 `dungeon_id`、`index` 带出那一件，这个副本的其他装备放弃。没选的副本在下次爬塔开始前自动带出基础价格最高的一件 | 已使用：爬塔选择 |
| `boss_status` | `GET /players/{openid}/world-boss` | 世界 BOSS 次数和冷却 | 未直接使用：已实现，机器人直接挑战，失败返回次数/冷却 |
| `boss` | `POST /players/{openid}/world-boss` | 世界 BOSS 挑战 | 已使用：世界BOSS |
| `rank` | `GET /world-boss/rank` | 世界排行榜 | 已使用：世界排行榜 |
| `market` | `GET /market` | 查看系统与玩家上架的装备，`source` 为 `system` 或 `player` | 已使用：市场 |
| `market_detail` | `GET /market/{id}` | 挂单详情 | 已使用：详情 |
| `listing` | `POST /market` | 上架 | 已使用：上架 |
| `buy` | `POST /market/{id}/buy` | 购买挂单 | 已使用：购买 |
| `cancel` | `DELETE /market/{id}` | 下架挂单 | 已使用：下架 |
| `dungeons` | `GET /dungeons` | 副本列表 | 已使用：副本（无参数） |
| `dungeon_guide` | `GET /dungeons/{id}` | 副本图鉴 | 已使用：副本图鉴 |
| `item` | `GET /items/{id}` | 物品图鉴 | 未直接使用：已实现，当前没有独立物品图鉴聊天指令；网站用 /api/v1/rules/catalog/items |
| `set` | `GET /sets/{name}` | 套装图鉴 | 未直接使用：已实现，当前没有独立套装图鉴聊天指令 |
| `recipes` | `GET /recipes` | 装备配方 | 已使用：合成（无参数） |
| `prop_recipes` | `GET /props/recipes` | 道具配方 | 已使用：道具合成（无参数） |
| `shop` | `GET /shop` | 查询已上架商品、价格和库存 | 已使用：商城 土罐／世界币（不带商品编号） |
| `admin_users` | `GET /admin/players` | 管理员查看玩家列表 | 已使用：用户列表 |
| `admin_action` | `POST /admin/players/actions` | 管理员操作 | 已使用：给代币、给世界币、给体力、给经验、给保底、给爬塔、给物品、批量给物品、删除物品、删除装备、给道具、删除道具、生成兑换码、补签、必遇、节日福利、给周卡、给月卡、给年卡、定制宝石、删除定制宝石、定制宝石列表、创建定制宝石、修改定制宝石、发放定制宝石 |

## 副本清扫与战报

1. 发送 `/副本` 查看编号和普通挑战的体力消耗。发送 `/副本图鉴 4` 可查看 4 号副本的怪物与奖池。
2. 发送 `/清扫 4` 立即消耗 200 体力。Bot 只提交一次清扫请求，由后端结算 4 场普通首领战和可能触发的隐秘战。体力不足、冷却中或编号无效时不扣费。
3. 结算消息会列出胜负、经验、战斗代币、入库物品及自动出售所得。发送 `/战报详情 1` 至 `/战报详情 4` 查看各场过程。隐秘战与对应主战同页，查看战报不扣体力。
4. Bot 只缓存每名玩家最近一次战报。下一次产生战报的战斗会替换旧战报，进程重启后缓存清空。

## 商城与市场怎么选

| 需求 | 先查询 | 再操作 |
| --- | --- | --- |
| 购买系统道具或永久副本经验加成 | `/商城 世界币`，查看 `GET /api/v1/shop` 的 `data.world` | 例如 `/商城 世界币 1 2`，购买体为 `{"kind":"world","index":1,"quantity":2}` |
| 购买副本礼盒 | `/商城 土罐`，查看同一响应的 `data.boxes` 及等级要求 | 例如 `/商城 土罐 1`，使用代币购买一件 |
| 购买装备 | `/市场`，再用 `/详情 挂单编号` 查看系统或玩家的装备 | `/购买 挂单编号 数量`，省略数量表示购买全部剩余件数 |
| 玩家寄售装备 | `/背包`，确认可交易装备的背包序号和持有数量 | `/上架 背包序号 数量 单价` 寄售，`/下架 挂单编号` 撤销自己的寄售 |

玩家不能上架仓库道具、材料或定制宝石。管理员可通过[商城管理接口](API协议.md)上架系统道具、礼盒和装备，权限按后端账号判定。系统商品价格为 0 表示免费，库存为 0 表示售罄。商城按列表中实际显示的数字编号购买，不按显示顺序推测编号。

## 全部机器人指令与别名

指令前缀沿用 NoneBot 的 `COMMAND_START` 配置，帮助与按钮会自动带前缀；示例配置使用 `/`、`.`、`。`，例如 `/整理背包`。下表列出主触发词和最低权限。管理员也可使用普通用户指令。尖括号为必填，方括号为可选。管理员游戏操作的目标使用角色 openid 或可解析为该编号的 @玩家。事件未提供 user_openid 时，注册时使用的 user_id 才是该角色的 openid。支持的批量操作可用“全服”。调整账号角色时只认可信登记的编号，不能依据可编辑的资料授予权限。

| 主指令及参数 | 别名 | 权限 | 操作键／入口 | 功能组 | 调用示例 |
| --- | --- | --- | --- | --- | --- |
| `注册` | — | 首次注册 | `POST /api/v1/auth/register` | 账号 | `/注册` |
| `签到` | `打卡` | 用户 | `checkin` | 角色 | `/签到` |
| `面板` | — | 用户 | `panel` | 角色 | `/面板` |
| `个人信息` | — | 用户 | `profile` | 角色 | `/个人信息` |
| `背包` | — | 用户 | `bag` | 背包装备 | `/背包` |
| `整理背包` | — | 用户 | `sort` | 背包装备 | `/整理背包` |
| `查看 <部位>` | `查看武器`、`查看护甲`、`查看手镯`、`查看项链`、`查看宝石` | 用户 | `equipped` | 背包装备 | `/查看 武器` |
| `装备详情 <背包序号>` | — | 用户 | `bag_detail` | 背包装备 | `/装备详情 1` |
| `装备 <背包序号>` | — | 用户 | `equip` | 背包装备 | `/装备 1` |
| `卸下 <部位>` | — | 用户 | `unequip` | 背包装备 | `/卸下 武器` |
| `强化 <部位> [目标等级]` | `强化武器`、`强化护甲`、`强化手镯`、`强化项链` | 用户 | `enhance` | 背包装备 | `/强化 武器` |
| `淬炼 <部位>` | `淬炼武器`、`淬炼护甲`、`淬炼手镯`、`淬炼项链` | 用户 | `temper` | 背包装备 | `/淬炼 武器` |
| `出售 <背包序号> [数量]` | — | 用户 | `sell` | 背包装备 | `/出售 1 2` |
| `批量出售 <背包序号> <背包序号> ...` | — | 用户 | `sell_many` | 背包装备 | `/批量出售 1 2` |
| `分解 <背包序号> [数量]` | — | 用户 | `decompose` | 背包装备 | `/分解 1` |
| `背包扩容 <背包序号>` | — | 用户 | `expand` | 背包装备 | `/背包扩容 1` |
| `合成 [配方编号]` | — | 用户 | `craft`；查询入口 `recipes` | 背包装备 | `/合成 1` |
| `仓库` | — | 用户 | `warehouse` | 背包装备 | `/仓库` |
| `使用 <编号> [数量或选择]` | — | 用户 | `prop_use` | 道具商城 | `/使用 1` |
| `道具合成 [产物名称] [数量]` | — | 用户 | `prop_craft`；查询入口 `prop_recipes` | 道具商城 | `/道具合成 小礼盒` |
| `商城 土罐 [副本编号] [数量] / 世界币 [编号] [数量]` | — | 用户 | `shop_buy`；查询入口 `shop` | 道具商城 | `/商城 世界币 1` |
| `兑换 <兑换码>` | — | 用户 | `redeem` | 道具商城 | `/兑换 abc` |
| `兑换码` | — | 用户 | `redeem_help`（本地帮助/战报缓存） | 道具商城 | `/兑换码` |
| `副本 [编号]` | — | 用户 | `dungeon`；查询入口 `dungeons` | 战斗战报 | `/副本 1` |
| `副本图鉴 <编号>` | — | 用户 | `dungeon_guide` | 战斗战报 | `/副本图鉴 1` |
| `清扫 <副本编号>` | `副本清扫` | 用户 | `sweep`，一次消耗 200 体力 | 战斗战报 | `/清扫 4` |
| `战报详情 [页码]` | — | 用户 | 读取最近的战报。清扫按主战分页，爬塔按副本分页，默认显示最后一页 | 战斗战报 | `/战报详情 1` |
| `爬塔` | — | 用户 | `tower` | 战斗战报 | `/爬塔` |
| `爬塔选择 [副本编号 序号]` | — | 用户 | `tower_pick` | 战斗战报 | `/爬塔选择 3 1` |
| `世界BOSS` | `世界boss` | 用户 | `boss` | 战斗战报 | `/世界BOSS` |
| `世界排行榜` | — | 用户 | `rank` | 战斗战报 | `/世界排行榜` |
| `市场` | — | 用户 | `market` | 市场交易 | `/市场` |
| `详情 <挂单编号>` | — | 用户 | `market_detail` | 市场交易 | `/详情 1` |
| `上架 <背包序号> [数量] <单价>` | — | 用户 | `listing` | 市场交易 | `/上架 1 100` |
| `购买 <挂单编号> [数量]` | — | 用户 | `buy` | 市场交易 | `/购买 1` |
| `下架 <挂单编号>` | — | 用户 | `cancel` | 市场交易 | `/下架 1` |
| `帮助` | `菜单`、`help` | 用户 | `help`（本地帮助/战报缓存） | 帮助菜单 | `/帮助` 或 `/帮助?` |
| `背包菜单` | — | 用户 | `bag_help`（本地帮助/战报缓存） | 帮助菜单 | `/背包菜单` |
| `超管菜单` | — | 管理员 | `admin_help`（本地帮助/战报缓存） | 管理员 | `/超管菜单` |
| `给代币 <目标> <数量或-全部>` | — | 管理员 | `admin_action`，`action=coins` | 管理员 | `/给代币 <玩家> 10` |
| `给世界币 <目标> <数量或-全部>` | — | 管理员 | `admin_action`，`action=world_coins` | 管理员 | `/给世界币 <玩家> -全部` |
| `给体力 <目标> <数量或-全部>` | — | 管理员 | `admin_action`，`action=stamina` | 管理员 | `/给体力 <玩家> 10` |
| `给经验 <目标> <数量或-全部>` | — | 管理员 | `admin_action`，`action=exp` | 管理员 | `/给经验 <玩家> 10` |
| `给保底 <目标> <数量或-全部>` | — | 管理员 | `admin_action`，`action=pity` | 管理员 | `/给保底 <玩家> 10` |
| `给爬塔 <目标> <数量>` | `给爬塔次数` | 管理员 | `admin_action`，`action=tower` | 管理员 | `/给爬塔 <玩家> 1` |
| `给物品 <目标> <物品名或编号> [数量]` | — | 管理员 | `admin_action`，`action=item` | 管理员 | `/给物品 <玩家> 0 1` |
| `批量给物品 <目标> <编号> <编号> ...` | — | 管理员 | `admin_action`，`action=items` | 管理员 | `/批量给物品 <玩家> 0 1` |
| `删除物品 <目标> <名称> [+强化等级] [数量或全部]` | `删物品` | 管理员 | `admin_action`，`action=remove_item` | 管理员 | `/删除物品 <玩家> 生锈铁剑 +2 全部` |
| `删除装备 <目标> <部位>` | `删装备` | 管理员 | `admin_action`，`action=destroy_equipped` | 管理员 | `/删除装备 <玩家> 武器` |
| `给道具 <目标> <名称> [数量]` | — | 管理员 | `admin_action`，`action=prop` | 管理员 | `/给道具 <玩家> 体力药（中） 1` |
| `删除道具 <目标> <名称> [数量或全部]` | `删道具` | 管理员 | `admin_action`，`action=remove_prop` | 管理员 | `/删除道具 <玩家> 体力药（中） 1` |
| `生成兑换码 <名称> [数量]` | — | 管理员 | `admin_action`，`action=redeem_code` | 管理员 | `/生成兑换码 体力药（中）` |
| `补签 <目标> [天数或全部]` | — | 管理员 | `admin_action`，`action=makeup` | 管理员 | `/补签 <玩家> 全部` |
| `必遇 [关闭] <目标>` | — | 管理员 | `admin_action`，`action=force` | 管理员 | `/必遇 关闭 <玩家>` |
| `节日福利 <物品名> <数量> / 关闭` | — | 管理员 | `admin_action`，`action=festival` | 管理员 | `/节日福利 礼盒碎片 1` |
| `用户列表` | — | 管理员 | `admin_users` | 管理员 | `/用户列表` |
| `给周卡 <目标>` | — | 管理员 | `admin_action`，`action=card`，`kind=week` | 管理员 | `/给周卡 <玩家>` |
| `给月卡 <目标>` | — | 管理员 | `admin_action`，`action=card`，`kind=month` | 管理员 | `/给月卡 <玩家>` |
| `给年卡 <目标>` | — | 管理员 | `admin_action`，`action=card`，`kind=year` | 管理员 | `/给年卡 <玩家>` |
| `定制宝石 <目标> <名称> <功能> ...` | — | 管理员 | `admin_action`，`action=gem` | 管理员 | `/定制宝石 <玩家> 测试宝石 保底` |
| `删除定制宝石 <名称>` | — | 管理员 | `admin_action`，`action=remove_gem` | 管理员 | `/删除定制宝石 测试宝石` |
| `定制宝石列表` | — | 管理员 | `admin_action`，`action=gem_list` | 管理员 | `/定制宝石列表` |
| `创建定制宝石 <名称> <功能> ...` | — | 管理员 | `admin_action`，`action=gem_create` | 管理员 | `/创建定制宝石 测试宝石 保底 金币` |
| `修改定制宝石 <名称> <功能> ...` | — | 管理员 | `admin_action`，`action=gem_update` | 管理员 | `/修改定制宝石 测试宝石 经验` |
| `发放定制宝石 <目标> <名称>` | — | 管理员 | `admin_action`，`action=gem_grant` | 管理员 | `/发放定制宝石 <玩家> 测试宝石` |
| `系统状态` | — | 管理员 | `GET /api/v1/system/health` | 系统状态 | `/系统状态` |
| `更新数据` | — | 已退役 | 不注册；规则由后端规则管理接口维护 | 已退役 | — |

`handlers.handle_register` 处理首次注册。`handlers.handle_command` 处理常规游戏指令，会先调用 `GET /api/v1/auth/me` 核对绑定的 `openid` 和已登记的 `user_id`。身份不一致时停止操作，通过后才调用 `profile_sync`。“系统状态”由 `status.handle_status` 独立处理，聊天指令限管理员使用。Bot 在内存中保存每人最近一次战报。普通玩家补签请使用补签符。

调用示例中的 `<玩家>` 需替换为实际 openid 或 @玩家；物品序号与名称按当前规则和背包选择。

## 代码核对入口

- [玩家路由与请求契约](../src/avalon_contracts/api/game.py)、[响应契约](../src/avalon_contracts/api/game_views.py)。
- [消息与注册处理](../../bot/nonebot/src/plugins/game/handlers.py)、[主指令与别名](../../bot/nonebot/src/plugins/game/commands.py)、[指令流程及二次确认](../../bot/nonebot/src/plugins/game/flows.py)、[调用后端的 SDK](../../bot/nonebot/src/sdk/resources.py)。
- [游戏操作分发](../src/avalon_server/application/game.py)。

NoneBot 健康接口为 `GET /health` 和 `GET /health/onebot`，无需聊天指令。后者在没有外部协议连接时返回 503。
后端和 NoneBot 独立启动。在 `servers/` 运行 `uv run app.py`，再在 `bot/nonebot/` 运行 `uv run bot.py`。详见 [启动与接入说明](../../README.md)。

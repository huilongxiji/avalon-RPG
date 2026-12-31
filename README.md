# Avalon RPG

阿瓦隆 RPG：统一 FastAPI 数据与计算后端，以及各端接入（NoneBot、桌面模拟器、Vue 管理端）。

```text
avalon-RPG/
├── servers/                     FastAPI 后端（独立 uv 项目）
│   ├── app.py                   启动及离线维护入口
│   ├── pyproject.toml           后端唯一的依赖与打包配置
│   ├── src/
│   │   ├── avalon_contracts/    共享数据模型、接口契约与错误码
│   │   ├── avalon_engine/       纯 Python 战斗与规则计算引擎
│   │   └── avalon_server/       FastAPI 应用、业务领域、HTTP/WS、存储
│   ├── resources/rules/         空规则库初始化用的规则种子和校验清单
│   ├── sql/migrations/          core、stats、sim 的表结构迁移
│   └── .env                     后端运行配置（不提交）
├── bot/
│   └── nonebot/                 QQ 机器人（独立 uv 项目，任意 OneBot V11 实现接入）
│       ├── bot.py               启动入口
│       └── src/
│           ├── sdk/             内置 SDK：调用后端 API（不依赖 NoneBot）
│           ├── tool/            消息工具：QQ Markdown、按钮、OneBot 兼容层
│           └── plugins/         NoneBot 插件：game、status、health、oops
├── web/                         Vue 网页接入端
└── data/                        运行数据库、序列、缓存与备份
```

## 启动后端

在 `servers/` 目录使用 uv 和 Python 3.12，依赖版本见 `servers/uv.lock`。

```sh
cd servers
uv run app.py
```

默认监听 `127.0.0.1:7900`。首次启动会创建 `servers/.env`、应用数据库迁移并为空规则库装入初始规则。开发时可运行 `uv run app.py --reload` 监听后端 Python 源码。系统环境变量优先于 `.env`。

| 配置 | 默认值 | 用途 |
| --- | --- | --- |
| `AVALON_API_HOST` | `127.0.0.1` | 后端监听地址。远程直连可指定服务器内网网卡地址，或在限制端口访问来源后监听 `0.0.0.0` |
| `AVALON_API_PORT` | `7900` | 后端 HTTP 与 WebSocket 共用端口 |
| `AVALON_DATA_DIR` | 仓库根目录的 `data/` | 数据库、序列、锁及静态站点。测试时建议使用独立绝对路径 |
| `AVALON_IDENTITY_SOURCES` | `127.0.0.1,::1` | 允许直接声明玩家身份的可信来源 IP，用逗号分隔。显式留空可关闭此能力 |
| `AVALON_CORS_ORIGINS` | 空 | 允许跨域访问的管理网站来源，如 `https://admin.example.com`，留空仅允许同源 |

**玩家编号是公开标识。** 可信来源能代玩家请求后端，包括带管理员角色的玩家。只有经过身份核验的专用服务才应使用该通道。默认配置会信任同机直连进程，共享主机需额外隔离。勿把公共代理、共享出口或普通客户端 IP 加入可信来源。部署检查见 [账号与来源管理](servers/docs/网站账号管理.md)。

### 本地与服务器测试

Apipost 的 `baseUrl` 填 `http://127.0.0.1:7900` 或 `http://服务器IP:后端端口`，不加 `/api/v1` 和结尾斜杠。公网访问凭据和业务数据请使用 HTTPS 或可信加密通道。可先匿名确认存活和就绪状态。

```sh
baseUrl=http://127.0.0.1:7900
curl -i "$baseUrl/health/live"
curl -i "$baseUrl/health/ready"
```

两次均应返回 HTTP 200 和 `{"ok":true}`。就绪检查返回 503 时，使用管理员登录会话或可信事件身份查询 `GET /api/v1/system/health`。详见 [Apipost 测试及权限说明](servers/docs/API协议.md)。

## 数据库与账号维护

`data/core.db` 保存账号、规则、玩家、交易、审计和统计 outbox，`data/stats.db` 保存统计，`data/sim/jobs.db` 保存模拟任务。**升级前先停服备份完整数据目录，包含 `sequences/`。** 使用已有数据库时直接迁移，保留原玩家存档。升级后的旧账号处理见 [账号管理](servers/docs/网站账号管理.md)。

除启动命令及离线生成哈希外，以下维护操作需先停止后端。在 `servers/` 目录按需执行，示例账号名和编号请替换为自己的测试数据。

| 命令 | 用途 |
| --- | --- |
| `uv run app.py migrate` | 应用表结构迁移 |
| `uv run app.py seed` | 仅为空规则库装入初始规则 |
| `uv run app.py create-admin operator` | 创建网站管理员，交互设置密码。可追加 `--openid 玩家编号` 首次绑定 |
| `uv run app.py create-user tester 玩家编号` | 离线创建普通用户并绑定玩家 |
| `uv run app.py bind-player operator 玩家编号` | 首次绑定已有账号，不能改绑 |
| `uv run app.py set-role 玩家编号 admin` | 按已登记的 `user_openid` 或 `user_id` 授予管理员权限，改用 `user` 恢复普通用户 |
| `uv run app.py set-password operator` | 设置网站密码，撤销原有登录会话 |
| `uv run app.py hash-password` | 只生成密码哈希，不连接数据库、不修改账号 |
| `uv run app.py apply-rule-patch 补丁名` | 校验、编译并更新当前规则，记录审计。已生效的补丁会跳过 |

**`uv run app.py reset-data --confirm` 会清空运行数据库，仅用于重置隔离测试环境。** 命令先备份三个数据库至数据目录的 `backups/`，再重建表结构和初始规则。重置后可按 [PATCHES](servers/src/avalon_server/domains/rules/patches.py) 的登记顺序重新执行仍适用的补丁。规则补丁不会自动备份。

## 升级体力、宝石编号和世界 BOSS

使用旧库时，先停服并备份 `data/`，在 `servers/` 执行 `uv sync --locked` 和 `uv run app.py migrate`。在 `web/` 执行 `npm ci && npm run build`，再按原方式启动服务。请同步部署后端、Bot 和网站。

- 迁移 0012 清除今天以前的世界 BOSS 排行伤害。已结算的直接清除，未发奖的先退出排行和生命计算，发奖成功后再清除。保留今日伤害、次数和击杀记录。旧默认生命从一万亿修正为 120 万，保留其他自定义值。
- 迁移 0013 将普通体力基础上限设为 2000，每满 10 级增加 200，特殊体力单独计算。定制宝石及活跃引用整体迁入 10 亿起的专用号段，普通装备和定制宝石分别使用 `sequences/item-id` 和 `sequences/sponsor-gem-id`。如外部工具缓存了宝石编号，请重新查询。
- 管理端支持[批量导入装备和怪物、修改装备编号及删除道具](servers/docs/规则管理.md#excel-批量新增)。

## 各接入端说明

- **NoneBot（`bot/nonebot/`）** 在 `.env.dev` 中将 `AVALON_API_URL` 指向后端，执行 `uv run bot.py`。使用任意支持 OneBot V11 的实现通过反向 WebSocket 连接 `ws://<HOST>:<PORT>/onebot/v11/ws`，配置与 `ONEBOT_ACCESS_TOKEN` 一致的连接凭据。后端仅应信任这台 Bot 主机实际直连时的源 IP。
  - 玩家发送 `/注册`，Bot 从事件读取 `user_openid`，缺失时使用 `user_id`。服务器保存身份绑定。新玩家发送 `/签到` 创建角色，已有玩家继续使用相同身份的存档。
  - `/商城 世界币` 和 `/商城 土罐` 查看系统道具、经验加成和副本礼盒。`/市场` 查看系统或玩家寄售的装备。玩家只能上架背包中的可交易装备。
  - `/副本` 查看副本编号，`/副本 4` 普通挑战，`/清扫 4` 立即消耗 200 体力清扫 4 号副本。发送 `/战报详情 1` 查看第一场及其隐秘战。
  - 后端契约变化后在 `bot/nonebot/` 执行 `uv run python tools/sync_sdk.py` 同步 SDK。追加 `--check` 只检查差异。
- **模拟器** 可在受信任的服务端代已核验的用户调用模拟 API。任务按账号隔离。普通桌面客户端不应直接声明任意玩家编号。
- **Vue 管理端（`web/`）** 仅管理员可以登录。运行 `npm ci && npm run dev` 连接后端，或运行 `npm run build` 输出至 `data/web/dist`。

## 接口与鉴权

后端共提供 130 个 HTTP 操作和 2 条 WebSocket 连接。所有受保护请求只发送一个 `Authorization: Bearer {{botToken}}`。后端以账号角色 `user` 或 `admin` 判定权限。

- 登录网站或从普通测试机调试管理接口时，向 `POST /api/v1/auth/login` 提交管理员账号密码。成功后从**响应头** `Authorization` 读取登录会话，取 `Bearer ` 后的内容作为 `botToken`，有效期 8 小时。
- 只有可信直连来源可以在 `botToken` 填已核验的玩家编号。注册请求也要带此请求头。调用 `GET /api/v1/auth/me` 核对 `role`、`openid` 和 `user_id`。
- 用户和管理员均可操作已绑定的本人角色、购买商品、使用本人模拟任务。账号、规则、玩家管理、商城维护、统计及接口定义仅向管理员开放。
- `/ws/live` 仅管理员可订阅。`/ws/sim/{job_id}` 仅任务所属账号可订阅。

[API 协议](servers/docs/API协议.md) 包含 Apipost 调试步骤、[副本清扫](servers/docs/API协议.md#副本清扫)、商城与市场的接口参数。Bot 接入可查阅 [玩家 API 与指令对照](servers/docs/玩家API与指令对照.md)。

## 代码检查

```sh
cd servers
uv run ruff check src
```

详细文档见 [架构与迁移范围](servers/docs/架构与迁移范围.md)、[API 协议](servers/docs/API协议.md)、[网站账号管理](servers/docs/网站账号管理.md)、[规则管理](servers/docs/规则管理.md) 和 [装备删除](servers/docs/装备删除.md)。

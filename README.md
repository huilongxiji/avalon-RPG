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
│   ├── resources/rules/         版本化初始规则快照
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

需要 uv 和 Python 3.12；在 `servers/` 目录按 `servers/uv.lock` 启动：

```sh
cd servers
uv run app.py
```

开发调试可使用 `uv run app.py --reload`，自动监听 `servers/src/` 下源码变化，默认监听 `127.0.0.1:7900`。

初次启动会自动生成 `servers/.env`、创建非空的 `AVALON_BOT_TOKEN` / `AVALON_SIM_TOKEN`、应用表结构迁移并装入初始规则（已有令牌和规则不会覆盖）。公网监听可在 `servers/.env` 中设置 `AVALON_API_HOST=0.0.0.0`。

## 数据库与账号维护

核心库位于 `data/core.db`（账号、规则、玩家、审计和统计 outbox），统计库位于 `data/stats.db`，模拟任务库位于 `data/sim/jobs.db`。后端停止状态下可在 `servers/` 目录执行维护命令：

```sh
cd servers
uv run app.py migrate
uv run app.py seed
uv run app.py create-admin 管理员用户名
uv run app.py set-password 管理员用户名
uv run app.py reset-data --confirm
uv run app.py apply-rule-patch 补丁名
```

`reset-data --confirm` 会先将现有 `core.db`、`stats.db`、`sim/jobs.db` 一致性备份至 `data/backups/`，再重建表结构并装入初始规则（生效版本含 272 件装备、67 套套装、87 个效果、26 条公式、117 只怪物）。

`apply-rule-patch` 一次性应用 `servers/src/avalon_server/domains/rules/patches.py` 里登记的规则数据补丁：先把当前规则归档为备份版本（可在网站回滚），再整体校验后写入；已应用过的补丁会跳过。重置数据后需要重新执行仍然适用的补丁（目前为 `2026-12-07-weapon-sets`、`2026-12-09-nvyao-round`、`2026-12-09-magic-resist`、`2026-12-10-world-boss`，按顺序执行）。

## 各接入端说明

- **NoneBot（`bot/nonebot`）**：在 `.env.dev` 中将 `AVALON_API_URL` 指向后端地址，`AVALON_API_TOKEN` 填入 `servers/.env` 的 `AVALON_BOT_TOKEN`，执行 `uv run bot.py`。
  - QQ 接入由使用者自行选择并配置任意 OneBot V11 实现（例如 goqbot），程序不放在本仓库。用反向 WebSocket 连接 `ws://<HOST>:<PORT>/onebot/v11/ws`，`access_token` 与 `.env.dev` 的 `ONEBOT_ACCESS_TOKEN` 一致。
  - 实现支持的扩展能力在 `.env.dev` 里声明：`GAME_SEND_MODE`（markdown / text）、`ONEBOT_PLAYER_ID`（openid / QQ 号）、`ONEBOT_INTERACTION`（按钮回调）、`ONEBOT_OPENID_LOOKUP`（get_openid）、`QQ_BOT_APPID`（群聊头像）。玩家按身份存档，换成另一种身份等于换一批新玩家。
  - 后端接口有变化时，在 `bot/nonebot` 执行 `uv run python tools/sync_sdk.py` 同步 SDK 用的接口定义；`--check` 只检查不修改。
- **桌面模拟器（并列仓库 `../avalon`）**：在“API 设置”中填写后端地址与 `servers/.env` 的 `AVALON_SIM_TOKEN`，拉取 `/api/v1/sim/desktop/catalog` 后在本地执行同源 `avalon_engine` 模拟。
- **Vue 网页端（`web/`）**：执行 `npm ci && npm run dev` 连接后端 API，或 `npm run build` 输出至 `data/web/dist`。

## 接口与鉴权

所有业务接口位于 `/api/v1`：

- `/health/live`、`/health/ready`：匿名健康与就绪探针。
- `/api/v1/system/health`：鉴权后的数据库、生效规则版本及模拟队列详情。
- `/docs`、`/redoc`、`/openapi.json`：仅网站 `admin`/`super` 会话可访问。
- `/ws/live`：规则与状态事件流；`/ws/sim/{job_id}`：按服务身份隔离的模拟进度。

代码检查：

```sh
cd servers
uv run ruff check src
```

详细文档见 [架构与迁移范围](servers/docs/架构与迁移范围.md)、[API 协议](servers/docs/API协议.md)、[网站账号管理](servers/docs/网站账号管理.md)、[规则管理](servers/docs/规则管理.md) 和 [装备删除](servers/docs/装备删除.md)。

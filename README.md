# Avalon RPG

阿瓦隆 RPG：统一鉴权后端、NoneBot、goqbot 和 Vue 管理网站。

```
avalon-RPG/
├── servers/                 后端独立 uv 工作区
│   ├── app.py               独立启动及离线维护入口
│   ├── src/avalon_server/   应用、业务领域、HTTP/WS、存储
│   ├── engine/             纯 Python 战斗引擎
│   ├── contracts/          客户端共享数据模型
│   ├── resources/rules/    版本化初始规则
│   ├── .env                后端配置（不提交）
├── bot/
│   ├── nonebot/            独立机器人工作区，配置 .env.dev
│   └── goqbot/             按平台放入原生程序，配置 config/config.yml
├── web/                    Vue 管理网站
├── sql/migrations/         core、stats、sim 的表结构迁移
├── data/                   数据库、日志、构建产物、缓存、备份
├── launcher/               根编排：后台守护、进程身份、监控、独立日志
├── main.py                 后台管理入口
└── avalon.toml             组件及监护配置
```

## 后台统一管理

在项目根目录执行 `uv run main.py`，默认后台启动四个组件。命令返回后可以关闭终端或断开 SSH；无需安装 screen，也无需手动添加 nohup。所有组件输出写入各自日志，编排日志只记录管理事件。

```sh
uv run main.py                         # 后台启动全部已配置组件
uv run main.py start servers --wait     # 单独启动后端并等待就绪
uv run main.py start nonebot            # 启动 NoneBot 及后端依赖
uv run main.py stop nonebot             # 单独停止，并等待确认
uv run main.py restart servers --wait   # 仅重启后端
uv run main.py status                   # 状态、PID、恢复次数、重载开关
uv run main.py status goqbot --json
uv run main.py reload servers nonebot   # 开启指定 Python 组件源码监听
uv run main.py reload nonebot --off
uv run main.py reload web --off         # 重启网站并关闭 Vite HMR
uv run main.py logs servers -f          # 只跟随后端日志，Ctrl+C 仅退出查看
uv run main.py logs nonebot -n 100
uv run main.py logs goqbot -f
uv run main.py logs web -f
uv run main.py logs launcher            # 只查看监护事件
uv run main.py stop all                 # 停止组件，保留后台监护
uv run main.py down                     # 停止所拥有组件并关闭监护
uv run main.py check servers            # 只读检查指定组件配置
```

组件名为 `servers`、`nonebot`、`goqbot`、`web`；`backend` 是 `servers` 的别名。`start` 递归启动依赖，`stop` 和 `restart` 保持其他组件的独立意图：停止后端时，依赖组件显示等待，不会将被手动停止的后端拉起。goqbot 缺程序或网站缺 npm 时，不妨碍单独启动后端。

默认启动命令在后台监护就绪后返回，组件可能还在安装依赖或等待健康检查；加 `--wait --timeout 180` 可等待目标组件就绪。`run` 是可选前台监护模式，组件日志仍分开，Ctrl+C 会结束该次监护。

健康监测覆盖新版后端 `/health/ready`、NoneBot、OneBot 连接和网站。连续失败后按退避间隔恢复；手动停止的组件保持停止。goqbot 自行下载、同步并重启，编排不覆盖已更新的运行副本，按精确程序路径和配置识别接替进程。

监护被意外杀死后，`status` 会显示已记录组件仍存活但缺少监护；再次 `start` 核验身份后接回，避免重复启动。监护不在时也可以 `stop` 或 `down` 清理已记录进程。首次从旧版前台编排切换，先 `uv run main.py down`，再运行新的启动命令。

详细行为、路径和故障处理见 [编排说明](launcher/README.md)。

## 后端独立启动

需要 uv 和 Python 3.12；uv 会按 `servers/uv.lock` 安装依赖。

```sh
cd servers
uv run app.py
```

开发时使用 `uv run app.py --reload`，只监听后端、引擎和共享模型源码。只启动一个 API 服务，默认 `127.0.0.1:7900`，不再有 Logic 7901。

初次启动会创建 `servers/.env`、生成空白 BOT/SIM 令牌、应用表结构并装入初始规则。已有令牌和规则不会覆盖。需要公网监听时在 `servers/.env` 设置 `AVALON_API_HOST=0.0.0.0`。

根编排已接入此独立入口；编排不导入后端业务包。独立启动和编排启动共用后端实例锁，已有独立实例时不会自动接管或结束它。

## 从旧测试数据库切换

新版核心库是 `data/core.db`，包含账号、规则、玩家、审计和统计待投递记录。统计仍在 `data/stats.db`，模拟任务在 `data/sim/jobs.db`。本次只提供新表结构，不转换旧账号和玩家数据。

如果旧 `stats.db` 或 `sim/jobs.db` 存在，启动会提示旧库。先在根目录执行 `uv run main.py down`，确认旧 API、Logic 及其他独立后端均已停止后，在 `servers/` 执行：

```sh
uv run app.py reset-data --confirm
uv run app.py create-admin 管理员用户名
uv run app.py
```

`reset-data` 先一致性备份当前 core/stats/sim 数据库至 `data/backups/`，再重新初始化。旧 `api.db`、`rules.db`、`game.db` 不会转换或删除。初始规则来自本次重构前生效版本 14，含 272 件装备；不带账号、玩家及统计历史。

创建管理员时隐藏输入密码，无默认密码、无公开注册接口。离线改密码：`uv run app.py set-password 用户名`。账号维护和表结构维护会拒绝在新后端运行期间执行。

## 其他组件

分别在对应目录启动：

```sh
# bot/nonebot
uv run bot.py

# web
npm ci
npm run dev
```

NoneBot 的 `.env.dev` 中 `AVALON_API_URL` 指向统一 API，`AVALON_API_TOKEN` 填入后端 `AVALON_BOT_TOKEN`。桌面模拟器使用 `AVALON_SIM_TOKEN`，两种令牌不能混用。后端不再自动改写机器人配置。

goqbot 由使用者按系统提供可执行程序，放在 `bot/goqbot/` 后自行运行；首次启动自动生成配置，正式配置路径为 `bot/goqbot/config/config.yml`。程序、配置、数据库不提交 Git。拉取更新和自行重启仍由 goqbot 自己完成。

## 接口与鉴权

所有业务接口位于 `/api/v1`。网站采用 Cookie 会话和 CSRF，角色为 viewer/editor/admin/super；机器人采用服务令牌和可信玩家身份；模拟器采用独立服务令牌，并按身份隔离任务。

- `/health/live`、`/health/ready`：匿名最小探针，只返回就绪与否。
- `/api/v1/system/health`：鉴权后的后端运行详情。
- `/docs`、`/redoc`、`/openapi.json`：仅网站 admin/super 会话可访问。
- `/ws/live`：网站规则与状态事件；`/ws/sim/{job_id}`：所属身份的模拟进度。

网站开发代理和生产静态页面均使用同一个 API。`npm run build` 将构建结果写到 `data/web/dist`，后端可直接提供页面；HTTPS 部署时设置 `AVALON_WEB_COOKIE_SECURE=true`。

## 开发与验证

```sh
# servers/
uv run ruff check src engine/src contracts/src
uv run app.py migrate
uv run app.py seed

# web/
npm run build
```

迁移 SQL 只修改结构；初始规则由独立 seed 服务管理。运行时不会生成迁移源码。测试程序保留在开发者临时目录，`test_*`、`tests/`、`conftest.py` 均由 Git 忽略。

后端领域及事务说明见 [架构与迁移范围](servers/docs/架构与迁移范围.md)，账号操作见 [网站账号管理](servers/docs/网站账号管理.md)，规则及装备操作见 [规则管理](servers/docs/规则管理.md) 和 [装备删除](servers/docs/装备删除.md)。

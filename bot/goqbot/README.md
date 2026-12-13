# 手动运行 goqbot

goqbot 是独立程序，完全由使用者手动管理。可执行文件、配置、数据库、身份映射、插件及日志全部放在 `bot/goqbot/`，不使用 Avalon 的 `data/`。

## 启动与停止

按操作系统和 CPU 架构放入合适的程序。以当前程序和配置为例，从项目根目录执行：

```sh
cd bot/goqbot
./goqbot -config config/config.yml
```

Windows 使用自己的可执行文件名：

```powershell
cd bot/goqbot
.\goqbot.exe -config .\config\config.yml
```

前台运行时按 Ctrl+C 停止；后台运行、登录、状态查询、更新、自行重启及其他维护方式，以该程序自己的功能为准。

配置路径目前为 `config/config.yml`；配置格式和首次生成流程由程序决定，不提供模板。`idmap.db` 是现有程序的身份映射库，采用 bbolt 格式，不要用 SQLite 操作。接入 NoneBot 所需地址和令牌也在本程序自己的配置中设置。

## 与 Avalon 的边界

Avalon 没有根编排程序：servers、nonebot 和 web 各自在自己的目录手动启动，同样不会启动、检查、停止、重启 goqbot 或读取它的日志。

goqbot 只是一个 OneBot V11 实现，用反向 WebSocket 连接 NoneBot 的 `ws://<HOST>:<PORT>/onebot/v11/ws`，`access_token` 与 `bot/nonebot/.env.dev` 的 `ONEBOT_ACCESS_TOKEN` 一致。替换成其他 OneBot V11 实现时，只需按替换程序的要求处理本目录和配置，并在 `.env.dev` 里按它支持的能力调整 `GAME_SEND_MODE`、`ONEBOT_PLAYER_ID` 等选项，不必修改 Avalon 代码。

## 数据与 Git

本目录在 Git 中仅提交 README 和 `.gitignore`；忽略规则由本目录自行维护。程序、配置、账号信息、数据库、插件和日志均留在本机。需要备份或迁移时，请单独保存本目录；跨系统部署应换用对应平台的可执行文件。

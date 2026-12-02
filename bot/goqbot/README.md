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

根 `main.py` 只管理 servers、nonebot 和 web，不启动、检查、停止、重启或读取 goqbot 的日志。`avalon.toml` 没有 goqbot 配置项。

替换成其他程序时，只需按替换程序的要求处理本目录和配置，不必修改 Avalon 的编排代码。

## 数据与 Git

本目录在 Git 中仅提交 README 和 `.gitignore`；忽略规则由本目录自行维护。程序、配置、账号信息、数据库、插件和日志均留在本机。需要备份或迁移时，请单独保存本目录；跨系统部署应换用对应平台的可执行文件。

# 统一 API 协议

后端只运行一个 HTTP 服务，由 `servers/app.py` 启动。所有业务请求直接进入应用服务对象；没有内部 HTTP 转发、内部令牌或 7901 端口；规则接口仅为旧 `/api/v1/rules/draft/*` 地址保留兼容别名（见 [规则管理](规则管理.md)）。

## 身份与权限

- 网站使用 `avalon_session` Cookie，登录入口为 `POST /api/v1/auth/login`。登录请求须带 `X-Avalon-Client: web`。账号通过离线维护命令创建，无公开注册接口。
- 登录和 `GET /api/v1/auth/me` 返回 `csrf_token`。网站写请求须带 `X-CSRF-Token`；Cookie 本身不足以授权写操作。
- `viewer` 查看规则和统计，`editor` 修改规则（实时生效）、备份快照及自检，`admin` 另可删除装备和回滚规则，`super` 另可管理网站账号。修改用户名、密码、角色、禁用账号会使已有会话失效。
- NoneBot 使用 `Authorization: Bearer <AVALON_BOT_TOKEN>`，提供 `X-Player-Openid`，并根据本地 SUPERUSERS 设置 `X-Actor-Superuser: true/false`。只有已经验证的 bot 令牌可以声明玩家身份；玩家请求每分钟上限为 120 次。写操作通过 `Idempotency-Key` 去重。
- 模拟器使用 `Authorization: Bearer <AVALON_SIM_TOKEN>`。任务所属身份取自服务令牌的数据库记录；请求参数和自定义身份头均不能改变任务归属。
- 服务令牌不能登录网站，网站会话不能替代 bot 或 sim 令牌。两个服务令牌必须不同。
- `/docs`、`/redoc`、`/openapi.json` 只对已登录的 `admin/super` 开放。在 Vite 开发页面登录后，可以通过同一域名访问 `/docs`。

## 资源入口

| 领域 | 路径 | 身份 |
| --- | --- | --- |
| 网站会话 | `/api/v1/auth/*` | 登录或网站会话 |
| 网站账号管理 | `/api/v1/admin/users/*` | super |
| 当前规则、版本 | `/api/v1/rules/current`、`/api/v1/rules/versions` | 网站会话 |
| 装备、公式、设定查询 | `/api/v1/rules/catalog/*` | 网站会话 |
| 装备、公式、设定修改，快照与自检 | `/api/v1/rules/items`、`/formulas`、`/settings`、`/snapshots`、`/validate` | editor；删除装备需 admin |
| 历史版本回滚 | `/api/v1/rules/versions/{id}/rollback` | admin |
| 完整规则管理 | `/api/v1/rules/manage/*` | 查询需网站会话，修改需 editor |
| 表达式检查 | `/api/v1/rules/expressions/check` | 网站会话及 CSRF |
| 玩家、背包、战斗、市场 | `/api/v1/players/*`、`/api/v1/market/*` 等 | bot |
| 游戏管理员命令 | `/api/v1/admin/players/*` | bot 及超管身份 |
| 定制宝石管理（列表、创建、修改、发放、删除） | `GET/POST /api/v1/sponsor/gems`、`PUT/DELETE /api/v1/sponsor/gems/{名称}`、`POST /api/v1/sponsor/gems/{名称}/grant` | admin |
| 模拟图鉴与任务 | `/api/v1/sim/*` | sim |
| 统计流水 | `/api/v1/stats/{kind}` | 网站会话 |
| 后端详细健康状态 | `/api/v1/system/health` | 网站会话或服务令牌 |
| 当前后端进程状态 | `/api/v1/system/services` | 网站会话 |

定制宝石：创建时写入装备规则（宝石栏、无属性、不能上架）并登记功能，归属为空；发放 `{"target": openid 或 QQ 号}` 放进背包 1 颗并归属该玩家，已归属别人返回 `owned`，玩家已持有返回 `held`；修改功能整体替换，立即生效；删除会从所有背包和宝石栏拿走并删除装备定义。机器人超管指令走 `admin_action` 的 `gem_list`、`gem_create`、`gem_update`、`gem_grant`、`remove_gem`，与网站共用同一套后端逻辑。

网站的旧 `/api/v1/catalog/*`、`/api/v1/edit/*` 和 `/api/v1/admin/rules/*` 已移除。装备模型没有 `retired` 字段；删除装备立即生效，并在同一事务内清理玩家持有引用，回滚规则不会重新发放被删除的装备。

## 响应与实时通知

成功统一返回 `{ "ok": true, "data": ..., "error": null }`，失败返回 `{ "ok": false, "data": null, "error": { "code": "...", "message": "...", "detail": {} } }`。HTTP 401 表示会话或令牌失效，403 表示权限不足，404 表示资源不存在，409 表示冲突，422 表示输入校验失败，429 表示限流，503 表示后端不可用。

`/ws/live` 使用网站 Cookie 并校验来源，订阅当前后端事件总线，持续重新验证会话。模拟任务使用 `/ws/sim/{job_id}`，通过 Authorization 请求头鉴权，每次读取都核对任务归属。令牌不放入 URL。网站事件流不包含其他身份的模拟任务进度。

`GET /health/live`、`GET /health/ready` 无需鉴权，只返回 `{"ok": true/false}`；未就绪返回 503。详细数据库、规则及任务信息仅通过已鉴权的系统接口获取。

`/api/v1/system/services` 只反映当前后端实例。各接入端独立连接本后端服务。

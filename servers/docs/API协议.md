# 统一 API 协议

`servers/app.py` 启动一个 FastAPI 服务，提供 **130 个 HTTP 操作**（125 个业务操作、2 个匿名探针、3 个接口文档入口）和 **2 条 WebSocket 连接**。业务请求直接进入应用服务，服务间无需内部 HTTP 转发、内部令牌或 7901 端口。规则编辑立即生效，兼容别名见 [规则管理](规则管理.md)。

## 用 Apipost 调试

在 Apipost 的 `avalon / main` 中先阅读「接入指南」，再选择环境和请求。下表按当前 FastAPI 的四个功能分组统计，核对旧集合时可使用 `GET /openapi.json`。

| 板块 | HTTP 操作数 | 用途 |
| --- | ---: | --- |
| 健康检查 | 4 | 匿名探针、详细健康状态和服务列表 |
| 后端计算 | 17 | 规则校验、表达式试算、配装计算和战斗模拟 |
| 数据操作 | 83 | 注册、登录、个人身份、业务查询、玩家操作和规则编辑。另附两条 WebSocket 连接说明 |
| 超管管理 | 26 | 玩家和账号管理、道具商品、装备挂单、订单、定制宝石和接口文档 |

Swagger 和 ReDoc 使用相同分组，省略两个匿名探针和三个文档入口。分组只用于导航，实际权限以各接口的鉴权要求为准。例如，数据操作中的删除装备和超管管理中的查询定制宝石均要求管理员权限。

### 环境与连通性

已有项目直接选择环境，跳到第 3 步。独立工作区也可以离线导入。

1. 在 Apipost 的「手动导入」中选「Postman」，导入 [Avalon RPG 接口集合](Avalon-RPG.postman_collection.json)。集合使用 Postman Collection V2.1，包含上述 HTTP 请求。参见 [Apipost 导入说明](https://wiki.apipost.cn/docs/project_set/import_project/manual_trigger/)。
2. 再分别导入 [本地环境](Avalon-local.postman_environment.json) 和 [服务器环境](Avalon-server.postman_environment.json)，选中要测试的环境。所有请求共用 `{{baseUrl}}`，无需另填前置 URL。
3. 先单独运行 `GET /health/live` 检查进程是否响应，再用 `GET /health/ready` 检查数据库、规则和模拟调度是否就绪。两个请求均应返回 HTTP 200 和 `{"ok":true}`。若就绪检查返回 503，可在鉴权后调用 `GET /api/v1/system/health` 查看详情。

| 环境 | `baseUrl` | 使用方式 |
| --- | --- | --- |
| 本地 | `http://127.0.0.1:7900` | 在 `servers/` 运行 `uv run app.py`，端口按本机配置调整。 |
| 服务器 | `http://服务器IP:后端端口` | 把模板中的 `192.0.2.1:7900` 换成真实 IP 和端口。地址末尾不加斜杠或 `/api/v1`。 |

远程直连时，后端需监听可访问的网卡地址，服务器防火墙或安全组需允许测试机访问该端口。仅监听 `127.0.0.1` 时只能从服务器本机连接。跨公网传送凭据请使用 HTTPS 或可信加密通道。

### 选择调用身份

管理员登录使用账号密码，两个匿名探针无需鉴权，这三项均不带 Bearer。其余请求只发送一条 `Authorization: Bearer {{botToken}}`，包括可信来源发起的注册请求。变量 `botToken` 只填 `Bearer ` 之后的内容。密码和管理员会话只保存在环境本地值，不要同步到云端或放进公开文档。

| 场景 | 如何填写 `botToken` | 可用条件 |
| --- | --- | --- |
| 从本地或远程测试管理接口 | 管理员登录后从响应头提取 `session.…` | 网站只允许管理员登录，会话有效期 8 小时 |
| Bot 代表玩家访问 | 经核验的事件 `user_openid`，缺失时使用 `user_id` | 调用端必须从 `AVALON_IDENTITY_SOURCES` 中的可信 IP 直连 |
| 本地隔离测试玩家接口 | 例如 `apipost_test_001`，并将 `openid` 填为相同的测试编号 | 后端允许本机直连，使用具备独立数据目录的测试实例 |

**玩家编号本身不能证明身份。** 来源地址只能用于区分经过隔离的可信进程。默认值 `127.0.0.1,::1` 会信任同机直连进程，允许它们声明任意已登记的玩家编号。不要将公共代理、共享出口或其他开发者的设备加入正式服可信列表。浏览器或代理请求应使用管理员登录会话；携带浏览器来源或转发标记的请求不接受直接声明玩家身份。详情见 [可信来源配置](网站账号管理.md)。

### 管理员登录与授权

1. 在环境的本地值中填写 `webUsername`、`webPassword`，向 `POST /api/v1/auth/login` 提交 `{"username":"{{webUsername}}","password":"{{webPassword}}"}`。
2. 成功后查看**响应头** `Authorization`，例如 `Bearer session.…`。若自动提取脚本未运行，请把 `session.…` 部分复制到 `botToken`。响应体 `data.user` 返回账号信息，无需从响应体找登录令牌。
3. 调用 `GET /api/v1/auth/me`，确认 `data.user.role` 为 `admin`。未绑定玩家的管理员也能管理账号、规则、商城和市场；操作本人角色需要先绑定玩家。
4. 在 `GET /api/v1/admin/users?q=玩家编号` 核对目标后，用 `PATCH /api/v1/admin/users/by-player/{player_id}/role` 调整角色。路径取已登记的玩家编号或平台账号，提交 `{"role":"admin"}` 授权，提交 `{"role":"user"}` 降回用户。此接口保留启停状态。按数字账号主键管理启停、密码和首次绑定见 [账号管理](网站账号管理.md)。
5. 使用完毕调用 `POST /api/v1/auth/logout` 撤销当前登录会话，清空本地 `botToken`。改密、调整角色或禁用账号后，旧的登录会话失效。

### 玩家首次注册与本地验证

正式接入时，Bot 从可信 OneBot 事件取身份，玩家只需发送 `/注册`。在本机调试时，建议启动独立测试实例，避免修改原有账号和角色。从 `servers/` 目录在一个终端启动后端。

```sh
AVALON_DATA_DIR="$(mktemp -d)" AVALON_API_HOST=127.0.0.1 AVALON_API_PORT=17900 AVALON_IDENTITY_SOURCES=127.0.0.1 uv run app.py
```

在另一个终端执行以下示例。Apipost 调试同一实例时将 `baseUrl` 改为 `http://127.0.0.1:17900`。若使用默认端口，改回 `7900`。

```sh
baseUrl=http://127.0.0.1:17900
curl -i -X POST "$baseUrl/api/v1/auth/register" \
  -H 'Authorization: Bearer apipost_test_001' \
  -H 'Content-Type: application/json' \
  -d '{"openid":"apipost_test_001","user_id":"900001"}'
curl -i "$baseUrl/api/v1/auth/me" -H 'Authorization: Bearer apipost_test_001'
```

- 注册时 `openid` 必填，`user_id` 为平台账号字符串。Bot 会同时提交两者。若没有 `user_openid`，两个字段均使用事件提供的 `user_id`。不要从聊天文字或可编辑的资料中读取身份。
- 请求头中的编号要与请求体 `openid` 一致；非 ASCII 字符、空格和百分号按 UTF-8 百分号编码，JSON 中保留原值。注册成功后直接沿用该 Bearer，核对 `data.user.openid`、`data.user.user_id` 及 `data.user.role`。
- 默认新账号为 `user`。重复注册或平台身份已被其他玩家占用时返回 409。已有相同 `openid` 且未登记平台账号的用户，可经核验后补齐绑定。玩家接口只允许操作自己的角色，游戏请求每个账号每分钟最多 120 次。
- 服务器直连使用 `http://服务器IP:后端端口`。不受信任的测试机可匿名检查存活与就绪，或使用管理员会话。普通用户联调请通过已核验发送者的可信服务，或在隔离的测试服务器本机运行测试。仅改变 `baseUrl` 不会改变调用权限。

### 调试顺序

1. 执行 `GET /api/v1/auth/me`。核对账号和玩家编号，新玩家可依次执行「同步账号和群」「签到及卡片奖励」「玩家面板」。
2. 游戏写操作可勾选 `Idempotency-Key`。同一操作重试沿用原值，新操作换新值。编号由 1～128 个英文字母、数字、下划线、句点、冒号或连字符组成。相同编号更换参数会返回 409。
3. 提交模拟后核对 `jobId`。需要手填时，单次战斗取 `data.job.id`，批量任务取 `data.id`。对比报告时，`previousJobId` 和 `jobId` 必须属于当前账号且均已完成，场景、配装、种子、次数和模拟参数应一致。

**不要在正式服整包运行。** 签到、挑战、交易、商城购买、改密、删除和规则保存等请求会改变数据。兼容 `draft` 路由也会直接改动生效规则。编辑或删除通用规则前，先查对应分类并核对 `ruleKey`、`ruleVersion` 和 `beforeHash`。

## 资源入口

下表路径均以 `/api/v1` 开头。

| 领域 | 路径 | 权限 |
| --- | --- | --- |
| 注册、登录 | `/auth/register`、`/auth/login` | 可信来源的事件身份、管理员账号密码 |
| 本人账号 | `/auth/me`、`/auth/logout` | 用户或管理员。退出只撤销会话 |
| 本人改密、账号管理 | `/auth/password`、`/admin/users` 及子路径 | 管理员 |
| 当前规则、图鉴、规则编辑和自检 | `/rules/*` | 管理员 |
| 玩家、背包、战斗、市场、商城 | `/players/*`、`/market/*`、`/shop` 等 | 已绑定玩家的用户或管理员，仅限本人。管理员补签另需管理员权限 |
| 玩家管理 | `/admin/players`、`/admin/players/actions` | 管理员 |
| 商城管理 | `/admin/shop/products`、`/admin/shop/listings` 及子路径、`/admin/shop/orders` | 管理员 |
| 定制宝石管理 | `/sponsor/gems` 及子路径 | 管理员 |
| 模拟图鉴与任务 | `/sim/*` | 用户或管理员，任务按账号隔离 |
| 统计流水 | `/stats/{kind}` | 管理员 |
| 后端详细健康状态 | `/system/health` | 用户或管理员 |
| 当前后端进程状态 | `/system/services` | 管理员 |

定制宝石创建后未归属任何玩家。向 `POST /api/v1/sponsor/gems/{name}/grant` 提交 `{"target":"玩家 openid"}` 发放 1 颗。已归属别人返回 `owned`，玩家已持有返回 `held`。修改会整体替换功能，删除会从所有背包和宝石栏移除该宝石并删除装备定义。[删除装备](装备删除.md)也会在同一事务内清理玩家持有记录和挂单。

## 角色与规则变更

- 玩家面板和管理员玩家列表中的 `stamina` 为普通体力，`stamina_cap` 为当前等级上限，`special_stamina` 单独记录。默认上限为 `2000 + (等级 // 10) × 200`。发放普通体力时用 `gained` 核对实际到账值。
- 普通装备号小于 1000000000。定制宝石使用单独序列，从 1000000000 起，由专属发放接口分配给玩家。
- 修改装备时，`PUT /api/v1/rules/items/{item_id}` 路径使用原编号，请求体的 `id` 是目标编号。保留原编号时两个值必须相同。请求体中的 0 仅在新建时表示自动分配。
- [Excel 导入](规则管理.md#excel-批量新增)需要管理员权限。请求模板返回二进制文件。预检和保存直接上传文件内容，保持 Bearer 请求头。
- 世界 BOSS 初始生命默认 120 万。首场扣血后当天上限锁定，历史排行只计算本次清理后保留的有效伤害。

## 副本清扫

`POST /api/v1/players/{openid}/dungeons/{id}/sweep` 仅允许用户或管理员操作已绑定的本人角色。先签到建角，再从 `GET /api/v1/dungeons` 选择副本编号。在群里可先发送 `/副本` 查看编号，再发送 `/清扫 4` 清扫 4 号副本。有效指令会立即扣除 200 体力，无需二次确认。

在「数据操作 → 玩家写入 · 建角、签到与冒险」中选「07 副本清扫」。填写 `openid` 与 `dungeonId`，发送空 JSON 对象 `{}`。建议启用 `Idempotency-Key`，同一次清扫重试时复用原值，下一次清扫换新值。以下示例会消耗测试角色的体力。

```http
POST /api/v1/players/apipost_test_001/dungeons/4/sweep HTTP/1.1
Host: 127.0.0.1:7900
Authorization: Bearer apipost_test_001
Content-Type: application/json
Idempotency-Key: apipost-sweep-001

{}
```

一次清扫共扣 **200 体力**，优先扣普通体力，不足部分扣特殊体力。整次清扫只占用一次副本冷却，无额外等级限制。后端为所选副本的每种首领至少安排一场，按首领原有权重随机补足 4 场后打乱顺序。若所有权重均为 0，剩余场次等概率抽取。每场独立满血开战，战败仍继续，获胜后结算奖励。每场主战获胜后按副本规则判定是否追加一场隐秘战。

清扫不触发体力返还、连战或探寻，不增加必遇次数，不累计或消耗装备掉落保底值，并保留普通副本符咒。

| 成功响应字段 | 如何验收 |
| --- | --- |
| `data.ok`、`data.dungeon.id`、`data.dungeon.name` | `ok=true` 表示完成清扫，允许全部战败。根据编号和名称核对目标副本 |
| `data.stamina`、`data.remaining`、`data.pity` | 本次消耗 200、剩余可用体力、清扫后保底值。`data.dungeon.stamina` 只表示普通副本挑战的体力消耗 |
| `data.fights[]` | 按发生顺序返回 4～8 场战斗。每条的 `slot` 为 1～4，`role=main` 的主战恰好有 4 场，`role=hidden` 的隐秘战沿用对应主战的序号 |
| `data.fights[].monster`、`battle`、`grant` | 在主战中按 `monster.id` 核对首领覆盖。每场的 `battle.won` 表示胜负，`battle.turns` 是逐回合战报，`grant` 为奖励明细，战败时为 `null` |
| `data.summary` 的胜负统计 | `wins` 为主战胜场数，`hidden_fights` 和 `hidden_wins` 分别为隐秘战场数和胜场数 |
| `data.summary` 的收益统计 | `exp` 和 `coins` 为所有胜场的经验与代币奖励。`sold_coins` 单列自动出售收入。`levels_gained` 为提升等级数。`stored` 和 `sold` 按名称汇总入库与自动出售数量 |

[集合](Avalon-RPG.postman_collection.json)中的成功示例选用 1 号副本「狼嚎矿洞」。该副本只有一种普通首领，主战均为白鬃头狼。第 3 场主战触发隐秘战，所以战报中有两条 `slot=3` 的记录。共消耗 200 体力，剩余 100，保底值仍为 35。

体力不足返回 HTTP 400 和 `error.code=no_stamina`。其中 `error.detail.stamina` 是所需体力 200，`error.detail.remaining` 是当前可用体力。尚未建角、找不到副本或仍在冷却时，分别检查 `no_user`、`no_dungeon` 和 `cooldown`。收到 `rules_invalid` 时，请核对副本中普通首领种类是否为 1～4 种。

结算失败返回 HTTP 503 和 `unavailable`，本次清扫事务回滚。主战分配、隐秘判定和各项加成见 [清扫与爬塔的执行方式](架构与迁移范围.md#清扫与爬塔的执行方式)。

## 系统商城、装备市场与订单

管理路径前缀为 `/api/v1/admin/shop`，仅限管理员。三个列表均支持 `page` 和 `size`，默认第 1 页、每页 20 条，最多 100 条。结果位于 `data.items`，总数为 `data.total`。

| 交易入口 | 谁可以上架 | 购买方式 |
| --- | --- | --- |
| 系统商城 `GET /api/v1/shop` | 管理员使用规则中的现有道具，无需自己持有。内置副本礼盒和永久经验加成也可管理 | 购买者按 `kind` 加数字 `index` 购买，消耗代币或世界币 |
| 装备市场 `GET /api/v1/market` | 玩家只能寄售背包中实际持有的可交易装备。管理员还可以按装备定义创建系统挂单，无需个人持有 | 购买者按装备挂单编号购买，使用代币 |

管理员独立定价允许 0，表示免费。单价、成交总额必须在 SQLite 非负整数可存储范围内，最大为 `9223372036854775807`。请求体使用 JSON 整数，避免用浮点数或字符串。管理员权限不会改变普通玩家上架接口的寄售规则。

### 系统商城

| 方法与路径 | 参数及效果 |
| --- | --- |
| `GET /products` | 可按 `kind=world`（世界币商品）、`kind=box`（副本礼盒）及 `enabled` 筛选。返回管理编号 `id`，如 `world-1`、`box-2` |
| `POST /products` | 新增世界币商品。必填已有道具编号 `prop_id` 和单价 `price`，可填 `stock` 和 `enabled`，默认不限量且上架。世界币商城重复商品返回 409 |
| `PUT /products/{id}` | 必填单价 `price` 和库存 `stock`。内置商品传 `price:null` 恢复规则价格。推荐携带 `expected_stock` 核对旧库存，包含不限量的 `null` |
| `PATCH /products/{id}/status` | 提交 `{"enabled":false}` 下架或 `{"enabled":true}` 恢复 |
| `DELETE /products/{id}` | 删除商品并保留历史订单。只需停售时请使用下架 |

`stock` 表示剩余件数，`null` 不限量，`0` 已售罄。先查得 `world-1` 库存为 20，再向 `PUT /api/v1/admin/shop/products/world-1` 提交下例，可将其改为免费且库存 30 件。若其他玩家已购买，库存不符会返回 409，请先刷新数据。

```json
{"price":0,"stock":30,"expected_stock":20}
```

使用已绑定的玩家账号调用 `GET /api/v1/shop`。从 `data.world` 或 `data.boxes` 选取商品，将条目的数字 `id` 作为购买时的 `index`。例如向 `POST /api/v1/players/{openid}/shop/buy` 提交 `{"kind":"world","index":1,"quantity":1}`。免费商品仍校验等级、限购次数和库存。响应中 `purchased_quantity` 为本次购买件数，`stock` 为成交后库存，`order_id` 用于核对订单。普通道具的 `quantity` 为仓库总数。

### 装备市场

| 方法与路径 | 参数及效果 |
| --- | --- |
| `GET /listings` | 按 `source=system` 或 `source=player`、`seller_openid`、`enabled` 筛选系统及玩家挂单 |
| `POST /listings` | 传入已有可交易装备编号 `item_id` 与单价 `unit_price`。可选 `quantity` 默认为 1，`enabled` 默认为 true。拒绝材料、定制宝石及不存在的装备 |
| `PUT /listings/{id}` | 用 `unit_price` 调整系统或玩家挂单价格。可选 `expected_quantity` 校验当前库存。只有系统挂单允许修改 `quantity`，范围 0～1000000 |
| `PATCH /listings/{id}/status` | 用 `enabled` 暂停或恢复出售，保留库存 |
| `DELETE /listings/{id}` | 强制下架。玩家剩余装备退回原卖家背包，退回失败时保留挂单。系统挂单不会发到管理员背包 |

例如管理员向 `POST /api/v1/admin/shop/listings` 提交 `{"item_id":0,"unit_price":12,"quantity":5,"enabled":true}`。先从当前规则核对编号 0 对应的装备，再使用返回的 `data.id` 查询挂单。装备编号 `item_id` 与挂单编号 `id` 不能混用。

玩家使用 `POST /api/v1/market` 提交 `{"index":1,"quantity":1,"unit_price":100}`。这里的 `index` 为本人背包序号，仍需通过持有量、可交易性、价格和手续费校验。其他玩家从 `GET /api/v1/market?with_rules=true` 查询在售装备，向 `POST /api/v1/market/{id}/buy` 提交 `{"quantity":1}` 购买，省略数量时提交 `{}` 购买全部剩余件数。玩家用 `DELETE /api/v1/market/{id}` 撤销自己的挂单。

### 查询订单

`GET /api/v1/admin/shop/orders` 按订单编号倒序分页。可组合筛选 `openid`（买家）、`seller_openid`（原卖家）、`product_id`（如 `world-1` 或装备挂单数字编号）和 `source`（`catalog` 商城、`system` 系统装备、`player` 玩家寄售、`legacy` 历史订单）。记录包含成交名称、数量、币种、单价、总额、手续费、卖家实收和成交时间。扣款、发货、库存和订单在同一事务中完成，删除商品或下架后历史记录仍可查询。

## 响应与实时通知

- 业务请求成功时返回 `{"ok":true,"data":{},"error":null}` 形式的响应，`data` 内容随接口变化。失败时读取 `error.code`、`error.message` 和 `error.detail`。HTTP 400 为业务失败，401 为凭据缺失或失效，403 为权限不足或来源不允许，404 为资源不存在，409 为冲突，422 为请求参数校验失败，429 为限流，503 为后端未就绪。
- 匿名探针只返回 `{"ok":true}` 或 `{"ok":false}`。请求 `/docs` 和 `/redoc` 时需携带管理员的 Bearer 请求头，返回的 HTML 已嵌入接口定义。浏览器地址栏不会自动携带令牌。也可在 Apipost 中用同一认证方式单独请求 `GET /openapi.json`。
- 在 Apipost 单独新建 WebSocket 连接，协议改为 `ws` 或 `wss`。握手时添加 `Authorization: Bearer {{botToken}}`，不要把令牌写入 URL。`/ws/live` 仅管理员可订阅规则与系统事件。`/ws/sim/{{jobId}}` 仅任务所属账号可订阅模拟进度。两条连接都持续验证凭据。

"""FastAPI 文档与 Apipost 共用的功能分组名称和展示顺序。"""

HEALTH = "健康检查"
COMPUTE = "后端计算"
DATA = "数据操作"
ADMIN = "超管管理"

OPENAPI_TAGS = [
    {"name": HEALTH, "description": "检查后端健康状态和服务可用性。匿名探针另见 /health/live 和 /health/ready。"},
    {"name": COMPUTE, "description": "校验规则、试算表达式、计算配装属性和模拟战斗。"},
    {"name": DATA, "description": "个人账号、业务查询、玩家操作和规则编辑。规则写入后立即生效。"},
    {"name": ADMIN, "description": "管理员专用。管理玩家、账号、商城商品、订单和定制宝石。"},
]

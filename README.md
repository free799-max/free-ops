# free-ops 运维平台

后端：Python + Django + DRF（PostgreSQL） ｜ 前端：vue-pure-admin 精简版（pure-admin-thin）

## 目录结构

```
free-ops/
├── backend/    # Django + DRF + simplejwt
└── frontend/   # pure-admin-thin
```

## 快速启动

### 后端（端口 8010）

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser   # 创建管理员账号
python manage.py runserver 127.0.0.1:8010
```

数据库默认连接 `127.0.0.1:5433/free_ops`（用户 free_ops），可用环境变量 `DB_HOST/DB_PORT/DB_NAME/DB_USER/DB_PASSWORD` 覆盖。

### 前端（端口 8848）

```bash
cd frontend
pnpm install
pnpm dev        # http://localhost:8848，已配置 /api 代理到 127.0.0.1:8010
```

登录：使用上面 `createsuperuser` 创建的管理员账号

### 测试与检查

```bash
cd backend && python manage.py test apps.cmdb apps.users
cd frontend && pnpm typecheck
```

## CMDB 设计

- **可配置模型**：`AssetModel` + `ModelField` 定义模型与字段（char/text/int/float/bool/date/datetime/enum/enum_multi/ref），实例数据存 EAV（`AssetInstance` + `InstanceValue` 分类型值列）
- **订阅**：`ModelSubscription`（用户或角色订阅模型）是查看实例数据的前置条件；超管豁免
- **权限**：`ModelPermission`（角色×模型：增/改/删）+ `FieldPermission`（角色×字段：读/写，多角色取并集，无配置默认放开）
- **关系**：`ModelRelation`（关系类型：源模型→目标模型）+ `InstanceRelation`（实例间关系）

## API 概览（统一响应 `{code, message, data}`）

| 路径 | 说明 |
| --- | --- |
| `POST /api/auth/login/` | 登录（JWT） |
| `GET /api/auth/user-info/` | 当前用户信息 + 权限汇总 |
| `/api/cmdb/models/` `/fields/` | 模型与字段（字段设计器） |
| `/api/cmdb/instances/?model=<code>` | 实例动态列表/详情/增改删；`?search=` 按名称搜索，`?<field_code>=` 精确过滤 |
| `/api/cmdb/instances/{id}/relations/` | 实例关系增删查 |
| `/api/cmdb/relations/` | 关系定义 |
| `/api/cmdb/subscriptions/` | 订阅管理 |
| `/api/cmdb/model-permissions/` `/field-permissions/`（含 `/bulk/`） | 权限配置 |

前端页面：资产管理（动态列/动态表单）、资产详情（含关系）、模型管理（字段设计器）、关系定义、订阅管理、权限配置，菜单位于「CMDB」分组。

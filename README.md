<div align="center">

# FreeOps 运维平台

**一站式轻量运维平台：CMDB 配置管理 · CI/CD 流水线 · 系统管理**

[![Demo](https://img.shields.io/badge/demo-online-brightgreen?style=for-the-badge)](https://free-ops.cacty.top)
[![Backend](https://img.shields.io/badge/backend-Django%20%2B%20DRF-092e20?style=for-the-badge&logo=django)](https://www.djangoproject.com/)
[![Frontend](https://img.shields.io/badge/frontend-Vue3%20%2B%20TS-42b883?style=for-the-badge&logo=vuedotjs)](https://vuejs.org/)
[![DB](https://img.shields.io/badge/database-PostgreSQL-336791?style=for-the-badge&logo=postgresql)](https://www.postgresql.org/)

🌐 **在线体验：<https://free-ops.cacty.top>**

</div>

---

## ✨ 功能特性

### 🗄️ CMDB 配置管理（核心模块）

- **可配置数据模型**：可视化模型/字段设计器，支持 14 种字段类型（文本、数值、枚举、多选枚举、日期时间、引用、JSON 等），字段分组、必填、唯一、默认值、字段模板库
- **实例数据管理**：动态列表格、组合查询、批量导入、行内快捷编辑、详情抽屉（数据详情 / 关联关系 / 关联表格）
- **数据变更记录**：字段级变更历史（新旧值对比），支持**一键回退**到任意历史版本
- **关系管理**：模型间关系定义（含基数约束）、实例关系维护、**关系图谱**可视化（拓扑图）
- **细粒度权限**：模型订阅（用户/角色）+ 角色×模型操作权限 + 角色×字段读写权限

### 🚀 CI/CD 流水线

- **流水线**：可视化流水线编排与执行
- **应用管理**：应用模板、应用配置、应用发布
- **配置中心**：基本配置、构建环境、资源映射，内置变量与管理配置示例
- **Jenkins 集成**：后端对接 Jenkins 执行构建部署

### ⚙️ 系统管理

- **用户管理**：用户与角色（多对多），角色菜单权限
- **通知管理**：多渠道通知发送
- **认证鉴权**：JWT（simplejwt）登录，按钮级权限控制

## 🧭 路线图

### 进行中

- **部署记录**（CI/CD）：对接 Jenkins 构建回调与部署流水记录，发布后可在记录中查看每次部署的完整日志
- **操作审计**（系统管理）：CMDB 模型与实例变更的审计日志采集，支持按操作人、模型与时间维度追溯

### 规划中

| 模块 | 规划内容 |
| --- | --- |
| 📈 监控中心 | 监控大盘、指标接入、服务器监控、中间件监控、服务监控、告警管理、日志查看、日志监控 |
| ⏱️ 任务中心 | 任务列表、定时任务、批量执行、脚本库、任务模板、任务编排、执行记录（全程留痕） |
| ☸️ 容器管理 | K8s 集群管理、节点管理、命名空间、工作负载、应用管理、镜像仓库、配置与密钥、容器终端 |
| 🎫 工单系统 | 我的工单、工单管理、工单分类、流程定义、审批中心、工单统计 |
| 🧩 服务编排 | 在流水线之上按应用/环境维度编排多服务发布顺序与依赖 |

### 🤖 AI 运维 Agent（规划）

对话式运维助手，打通平台已有数据与执行能力：

- **CMDB 数据问答**：自然语言查询资产（"生产环境有哪些 MySQL 实例？"），自动翻译为 CMDB 组合查询并回表展示
- **批量执行命令**：对话生成批量执行任务（"给所有 web 服务器清理磁盘"），对接任务中心的目标选择、脚本执行与执行记录，高危操作需人工确认
- **告警排查**：联动监控中心告警，自动拉取关联资产、近期变更（CMDB 变更记录）与日志，给出排查路径与根因建议

## 🛠 技术栈

| 端 | 技术 |
| --- | --- |
| 后端 | Python · Django · DRF · simplejwt · PostgreSQL |
| 前端 | Vue 3 · TypeScript · Vite · Pinia · Naive UI（基于 pure-admin-thin） |

## 📁 目录结构

```
free-ops/
├── backend/            # Django + DRF
│   ├── apps/
│   │   ├── cmdb/       # CMDB：模型/字段/实例(EAV)/关系/订阅/权限/变更记录
│   │   ├── cicd/       # 流水线、应用发布、Jenkins 集成
│   │   ├── notify/     # 通知渠道与发送
│   │   └── users/      # 用户与角色
│   └── config/         # 设置、URL、统一响应/异常
└── frontend/           # Vue 3 + pure-admin-thin
    └── src/views/      # cmdb / cicd / system / ...
```

## 🚀 快速启动

### 后端（端口 8010）

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser   # 创建管理员账号
python manage.py runserver 127.0.0.1:8010
```

数据库默认连接 `127.0.0.1:5433/free_ops`（用户 free_ops），可用环境变量 `DB_HOST / DB_PORT / DB_NAME / DB_USER / DB_PASSWORD` 覆盖。

### 前端（端口 8848）

```bash
cd frontend
pnpm install
pnpm dev        # http://localhost:8848，已配置 /api 代理到 127.0.0.1:8010
```

登录：使用上面 `createsuperuser` 创建的管理员账号。

### 测试与检查

```bash
cd backend && python manage.py test apps.cmdb apps.users
cd frontend && pnpm typecheck
```

## 🗄️ CMDB 设计

- **可配置模型**：`AssetModel` + `ModelField` 定义模型与字段，实例数据存 EAV（`AssetInstance` + `InstanceValue` 分类型值列）
- **变更记录**：`InstanceChange` 记录实例字段级变更（新增/修改/删除/回退），修改含新旧值 diff，删除含全量快照，回退复用写入校验链路
- **订阅**：`ModelSubscription`（用户或角色订阅模型）是查看实例数据的前置条件；超管豁免
- **权限**：`ModelPermission`（角色×模型：增/改/删）+ `FieldPermission`（角色×字段：读/写，多角色取并集，无配置默认放开）
- **关系**：`ModelRelation`（关系类型）+ `ModelRelationBinding`（模型间绑定，含基数约束）+ `InstanceRelation`（实例间关系）

## 📡 API 概览

统一响应格式 `{code, message, data}`。

| 路径 | 说明 |
| --- | --- |
| `POST /api/auth/login/` | 登录（JWT） |
| `GET /api/auth/user-info/` | 当前用户信息 + 权限汇总 |
| `/api/cmdb/models/` `/fields/` | 模型与字段（字段设计器） |
| `/api/cmdb/instances/?model=<code>` | 实例动态列表/详情/增改删；`?search=` 按名称搜索，`?<field_code>=` 精确过滤 |
| `/api/cmdb/instances/{id}/history/` | 实例变更记录（分页） |
| `POST /api/cmdb/instances/{id}/rollback/` | 回退到指定变更前的字段值 |
| `/api/cmdb/instances/{id}/relations/` | 实例关系增删查 |
| `/api/cmdb/relations/` | 关系定义 |
| `/api/cmdb/subscriptions/` | 订阅管理 |
| `/api/cmdb/model-permissions/` `/field-permissions/`（含 `/bulk/`） | 权限配置 |
| `/api/cicd/...` | 流水线 / 应用配置 / 发布 / 构建环境 |
| `/api/notify/...` | 通知渠道与记录 |

---

<div align="center">

**Demo：<https://free-ops.cacty.top>** ｜ 欢迎体验与反馈

</div>

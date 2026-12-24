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

- **[资产同步](docs/cmdb-asset-sync.md)** 支持阿里云、腾讯云、华为云、AWS、OpenStack 的主机与网络配置采集，以及 NetBox 和机房清单导入。在数据源设置同步范围和周期，由[任务平台 Worker](docs/task-workers.md)采集，差异在 CMDB 复核。
- **可配置数据模型**：可视化模型/字段设计器，支持 14 种字段类型（文本、数值、枚举、多选枚举、日期时间、引用、JSON 等），字段分组、必填、唯一、默认值、字段模板库
- **实例数据管理**：动态列表格、组合查询、批量导入、行内快捷编辑、详情抽屉（数据详情 / 关联关系 / 关联表格）
- **数据变更记录**：字段级变更历史（新旧值对比），支持**一键回退**到任意历史版本
- **关系管理**：模型间关系定义（含基数约束）、实例关系维护、**关系图谱**可视化（拓扑图）
- **细粒度权限**：模型订阅（用户/角色）+ 角色×模型操作权限 + 角色×字段读写权限

### 🚀 CI/CD 流水线

- **流水线**：可视化流水线编排与执行
- **应用管理**：应用模板、应用配置、应用发布
- **配置初始化**支持配置比对、配置回写和服务初始化。服务器逐台比对并下发配置文件，纳入 systemd/supervisor 管理。容器服务初始化时，先检查清单中指定的命名空间，缺失时自动创建，再下发资源。集群凭证需要对 `namespaces` 有 `get` 权限，自动创建时还需要 `create` 权限。连接凭证统一取自凭证管理。
  - 管理员进入各操作页签时默认看到最近一次结果，点击「执行历史」可分页查阅本部署配置下的操作记录。历史保留执行人、时间、状态、版本、配置差异和目标日志，省略配置原文及 Secret 差异。服务初始化会保存已拉取的 Jenkins 构建日志，最多保留末尾 20 万字符。
  - 资源下发后，平台等待 Deployment 和 StatefulSet 就绪，整批最长等待 120 秒。失败时最多检查 3 个异常 Pod，展示告警事件和容器日志。每次读取最多 80 行、8 KiB，重启过的容器还会读取上一次运行的日志。
  - 启动诊断需要对 `replicasets`、`pods` 和 `events` 有 `list` 权限，对 `pods/log` 有 `get` 权限。缺少权限时，执行日志会显示读取失败的原因。
- **配置中心**：基本配置、构建环境、资源映射，内置变量与管理配置示例
- **Jenkins 集成**：后端对接 Jenkins 执行构建部署

### ⏱️ 任务中心

- **多引擎任务**：Ansible / Terraform / Helm 模板，绑定 Git 仓库、分支/Tag/Commit 与入口路径
- **变量注入**：模板变量定义、环境变量集、运行时覆盖，敏感值支持 `secret://` 引用密钥库并在执行时解密
- **执行模型**：数据库队列 + 独立 Worker，租约/心跳/超时/取消，日志按序增量拉取
- **Terraform**：MinIO/S3 远端 state，使用 Terraform 原生锁（`use_lockfile`）
- **Helm**：面向现有 K8s 集群，kubeconfig 从密钥库解析
- **触发方式**：手动、API、cron 定时；Git Webhook 预留
- **[任务流](docs/task-flow-plan.md)**：组合多个任务模板为可视化 DAG，支持串并行汇聚、条件分支、延迟、结构化输出传递、失败策略/自动重试/超时/取消、失败节点续跑、实例重叠策略与幂等防重，以及手动、API、cron 触发

### ⚙️ 系统管理

- **用户管理**：用户与角色（多对多），角色菜单权限
- **通知管理**：多渠道通知发送
- **认证鉴权**：JWT（simplejwt）登录，按钮级权限控制

### 🔐 密钥管理

- **加密密钥库**：敏感值经 Fernet 对称加密落库，主密钥由环境变量 `SECRET_ENCRYPTION_KEY` 注入
- **八类结构化凭证**：主机账号、通用密码、SSH 私钥、API 令牌、云访问密钥、Kubeconfig、TLS 证书、自定义。账号、端口、AccessKey ID、请求头等非敏感信息单独展示，敏感字段加密保存；多字段类型（如证书 + 私钥）使用带版本标记的 JSON 信封，兼容历史单值数据
- **服务器账号规划**：主机账号凭证自带 `username` / `port` / 提权方式，绑定后优先于 CMDB 的 `ssh_user` / `ssh_port`，同一台机器可切换 root / ops / deploy 等不同账号；密码与密钥两种登录方式按 CMDB `ssh_auth_type` 生效，界面会明确提示当前生效槽位
- **资源槽位**：配置凭证弹窗按资源类型只展示相关槽位——主机为「密码登录 / 密钥登录」，K8s 为「Kubeconfig / API 令牌」，数据库/中间件为「账号密码 / API 令牌」；实例绑定优先于凭证模板，未覆盖时显示「继承模板」
- **凭证模板**：按凭证类型新建模板（与凭证库同样的八类与字段），关联一个或多个 CMDB 模型；实例未单独绑定时自动回落到模板，同一模型同一用途只允许一个模板，保证执行解析唯一
- **类型强校验**：用途与凭证类型在前后端同时校验（如 SSH 私钥槽位不能绑定密码类型），避免「选了但执行时拿不到凭证」；选择器展示账号、端口、AK、集群等摘要并支持搜索、按兼容类型过滤、就地新建
- **引用解耦**：Git / Jenkins 等 CICD 凭证支持 `secret://<id>` 引用密钥库条目，执行时才解密，明文不落库
- **访问审计**：查看明文、绑定/解绑/换绑、被任务/流水线引用使用均记录审计日志
- **权限两级**：普通用户管理自己的密钥及其关联，管理员可管理全部

## 🧭 路线图

### 进行中

- **部署记录**（CI/CD）：对接 Jenkins 构建回调与部署流水记录，发布后可在记录中查看每次部署的完整日志
- **操作审计**（系统管理）：CMDB 模型与实例变更的审计日志采集，支持按操作人、模型与时间维度追溯

### 规划中

| 模块 | 规划内容 |
| --- | --- |
| 📈 监控中心 | 监控大盘、指标接入、服务器监控、中间件监控、服务监控、告警管理、日志查看、日志监控 |
| ☸️ 容器管理 | K8s 集群管理、节点管理、命名空间、工作负载、应用管理、镜像仓库、配置与密钥、容器终端 |
| 🎫 工单系统 | 我的工单、工单管理、工单分类、流程定义、审批中心、工单统计 |
| 🧩 服务编排 | 在流水线之上按应用/环境维度编排多服务发布顺序与依赖 |

### 🤖 AI 运维 Agent（规划）

对话式运维助手，打通平台已有数据与执行能力：

- **CMDB 数据问答**：自然语言查询资产（"生产环境有哪些 MySQL 实例？"），自动翻译为 CMDB 组合查询并回表展示
- **批量执行命令**：对话生成批量执行任务（"给所有 web 服务器清理磁盘"），对接任务管理（待开发）的目标选择、脚本执行与执行记录，高危操作需人工确认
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

密钥管理模块需要主密钥环境变量 `SECRET_ENCRYPTION_KEY`（不配置时仅密钥库加解密接口报错，其他功能不受影响）：

```bash
# 生成主密钥（安装依赖后）
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
export SECRET_ENCRYPTION_KEY=<上面生成的值>
# 部署后自检主密钥可用
python manage.py secret_check
```

### 统一调度与执行

执行迁移后，在项目根目录运行 `pm2 startOrRestart ecosystem.config.cjs --only free-ops-scheduler,free-ops-worker`。自动化执行、资产同步、监控告警和 Jenkins 日志归档由同一个 Worker 订阅，默认最多并发 4 个任务。旧版升级、工作池配置和扩容见[任务平台部署说明](docs/task-workers.md)。

调度器每 5 秒检查待归档记录。Jenkins 构建身份不匹配或已被清理时，系统停止重试，保留原有日志和已完成的发布结果。临时网络故障稍后自动重试。需要单次手工补录时，可在后端目录运行 `python manage.py release_log_worker --once`。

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
- **连接字段与凭证约定**：主机模型（vm/physical_machine/cloud_vm）用 `ssh_port`(缺省22)/`ssh_user`/`ssh_auth_type`(password|key)，cloud_vm 另可用 `ssh_addr` 指定登录地址（缺省取 `private_ip` 回退 `public_ip`）；k8s_cluster 用 `api_server`、`tls_skip_verify` 跳过证书校验。凭证字段（`ssh_password`/`ssh_key`/`kubeconfig`/`api_token`）**不在 CMDB 存值**，统一在密钥管理的「资源关联 / 凭证模板」中绑定到实例或模型（实例绑定优先于凭证模板），解析时解密并记审计；主机账号凭证内的 `username`/`port` 优先于 CMDB 的 `ssh_user`/`ssh_port`，未填写时才回落；password 类型字段在 API 输出恒为空、不可写入、变更记录跳过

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
| `/api/task/flows/` `/api/task/flow-versions/` `/api/task/flow-runs/` | 任务流定义与草稿、发布版本快照、执行实例（启动/取消/续跑/重跑） |
| `/api/cicd/...` | 流水线 / 应用配置 / 发布 / 构建环境 |
| `GET /api/cicd/deploy-configs/{id}/provision-context/` | 初始化弹窗上下文（默认服务名/配置文件路径、目标主机或资源清单） |
| `POST /api/cicd/deploy-configs/{id}/provision/` | 执行配置比对 / 配置回写 / 服务初始化（默认全部目标，管理员） |
| `GET /api/cicd/deploy-configs/{id}/provision-history/?action=config_compare` | 按操作分页查询执行历史（管理员） |
| `GET /api/cicd/deploy-configs/{id}/provision-history/{record_id}/` | 查看执行结果、差异和日志（管理员） |
| `POST /api/cicd/deploy-configs/{id}/build/` | 服务初始化按所选标签/分支打包（无发布计划时自动创建内部计划，管理员） |
| `/api/secret/secrets/` | 密钥库 CRUD（加密存储，列表/详情不回传明文） |
| `POST /api/secret/secrets/{id}/reveal/` | 查看密钥明文（记录审计） |
| `/api/secret/bindings/`（含 `/batch/`） | 密钥-资源关联（实例绑定，批量绑定/换绑/解绑） |
| `/api/secret/templates/`（含 `/reveal/`） | 凭证模板 CRUD，模板关联多个 CMDB 模型，可按模型/用途筛选 |
| `/api/secret/access-logs/` | 密钥访问审计日志 |
| `/api/notify/...` | 通知渠道与记录 |

---

<div align="center">

**Demo：<https://free-ops.cacty.top>** ｜ 欢迎体验与反馈

</div>

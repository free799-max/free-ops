# 运维平台 AI Agent 接入方案（一期：CMDB + CI/CD）

> 状态：待评审（v2，按评审意见修订：单服务同端口 / 模型配置进系统设置 / 项目成员可发布）
> 范围：只做 CMDB 资产查询 / 关联关系、CI/CD 应用查询 / 发布历史 / 发起发布；工单与监控放到二期。
> 技术路线：Django ASGI + 异步 Agent 循环（预留 LangGraph）+ LiteLLM + PostgreSQL(pgvector) + Vue 3（自建 SSE）

---

## 1. 目标与边界

### 1.1 一期目标

| # | 用户能说 | Agent 要做 |
|---|---|---|
| 1 | "电商项目下有哪些云主机？" | 解析项目 → 查 project 实例 → 按 ref 字段查实例列表 |
| 2 | "这台机器关联了哪些系统 / 主机？" | 查实例一跳关系，必要时做 2 跳遍历 |
| 3 | "order-api 最近 5 次发布是什么情况？" | 按应用 + 环境查发布记录，汇总状态/版本/耗时 |
| 4 | "把 order-api 发布到 test，用 origin/master" | 生成发布预览 → 用户确认 → 调用 execute → 返回记录 id 与跟踪入口 |
| 5 | "这个应用有哪些分支可以发？" | 查 git-refs，区分分支 / 标签 |

### 1.2 明确不做（一期）

- 工单提交、监控查询（二期，接口已在 `apps/ticket`、`apps/monitor` 就绪，工具层可平移）
- RAG / 知识库问答（二期，pgvector 表结构预留）
- 多智能体、自动规划长任务链
- 让 Agent 直接写数据库、直接操作 Jenkins / K8s
- 在 IM（钉钉/企微）里接入

### 1.3 关键原则

1. **复用现有 DRF API**：Agent 不绕过权限，所有读写都带当前用户 JWT 走 `/api/cmdb`、`/api/cicd`（同进程回环调用）。
2. **写操作两段式**：`prepare → 用户确认 → execute`，预览参数由服务端签名存储，LLM 不能中途改参数。
3. **权限就低不拔高**：Agent 与网页端同权。管理员可发布；**项目成员经新权限类也可发布**；非成员 403。
4. **审计可回溯**：每次工具调用、每次确认、每次发布都落表，能回答"谁让 Agent 做了什么"。
5. **单服务单端口**：不新增进程与端口，Agent 作为 Django 应用随后端一起部署、一起重启。

---

## 2. 总体架构（同服务、同端口）

```
┌──────────────────────────────────┐
│ Vue 3 前端                        │
│  AgentChat 抽屉（layout 全局挂载）  │
│  fetch + SSE  /api/assistant/...  │
│  系统管理 → AI 模型（管理员配置）    │
└───────────────┬──────────────────┘
                │ 同源请求，Bearer JWT
                ▼
┌──────────────────────────────────┐
│ Django ASGI :8010（uvicorn）       │
│  ├─ apps.assistant                │
│  │   ├─ 异步 SSE 视图（Django async）│
│  │   ├─ Agent 循环（agent.py）   │
│  │   ├─ LiteLLM（进程内 SDK）      │
│  │   └─ 回环 httpx → 本机 /api     │
│  ├─ /api/cmdb  /api/cicd（原样）   │
│  ├─ apps.secret（CMDB 凭据等）    │
│  └─ AiModelConfig（Key 密文）/ …   │
└───────────────┬──────────────────┘
                │
        PostgreSQL（同库）
```

### 2.1 为什么不单独起服务

评审结论：**不新增端口**。Agent 作为 `apps.assistant` 挂在现有 Django 上，部署形态不变：

- 开发/生产都用 ASGI（uvicorn）跑 `config.asgi:application`，端口仍是 `:8010`；前端 `/api` 代理无需新增规则。
- 少一个进程、少一套 env、少一处鉴权转发；会话/审计/模型配置直接走 Django ORM 和 migration。
- 工具仍走本机 HTTP `/api/...`（带用户 JWT），保证权限、订阅、字段权限与网页端完全一致；回环调用耗时 1–5ms，可忽略。

**代价与边界**：LLM 流式与平台接口共享事件循环。uvicorn 单进程 async 下，几十路并发对话没问题；但如果出现"大量长对话 + 大报表导出"同时打满，需要扩 worker 或把 Agent 拆出去。代码已按 app 隔离（`apps/assistant`），届时拆成独立服务只需把视图换成 FastAPI，工具层与提示词不用动。

### 2.2 关键选型

| 层 | 选型 | 说明 / 备选 |
|---|---|---|
| Web 运行时 | **uvicorn（ASGI）** | 新增 `config/asgi.py`；`requirements.txt` 加 `uvicorn[standard]` |
| SSE 视图 | **普通 Django async view** + `StreamingHttpResponse` | 手动复用 JWT/API Key 认证；不引入额外 DRF 扩展 |
| Agent 编排 | 一期 **异步循环**（`agent.py`）；二期 **LangGraph** `StateGraph` | 一期用确定性循环 + 服务端确认动作，少一层运行时；多步规划成为刚需时替换 |

> 实现说明（MVP）：一期先用确定性异步循环（`apps/assistant/agent.py`）实现"流式 + 工具调用 + 确认"，
> 状态落 `assistant_pending_action`，不引入额外运行时依赖；等多步规划/子图复用成为刚需时再把循环替换为
> LangGraph 图（工具、提示词、确认接口不变）。
| 模型接入 | **LiteLLM SDK** | 配置从数据库读（系统设置里维护），支持 OpenAI 兼容 / DeepSeek / Qwen / Ollama |
| 默认模型 | DeepSeek-V3.2 / Qwen3 / GLM-4.6 | 工具调用稳定；私有化用 vLLM 跑 Qwen3-32B，同样按 OpenAI 兼容接入 |
| 工具 HTTP | httpx AsyncClient | 回环调用 Django API；超时、重试、错误映射 |
| 校验 | Pydantic v2 | 工具入参强类型；枚举/ID 校验 |
| 存储 | PostgreSQL + Django ORM | 会话/消息/审计/待确认动作/模型配置/项目成员 |
| 会话状态 | 业务表 + `assistant_pending_action` | 确认/恢复不依赖外部运行时；LangGraph checkpoint 留到替换编排时再加 |
| 向量（预留） | pgvector + bge-m3 | 一期不建表，二期做运行手册/字段说明检索 |
| 前端 | 自建 SSE composable + naive-ui | 可控性和现有设计一致；`@ai-sdk/vue` 作为备选 |
| Markdown | markdown-it + highlight.js + dompurify | 表格/代码块/链接；XSS 过滤 |

> 说明：`@ai-sdk/vue` 的 `useChat` 能省流式状态管理，但要求后端实现 AI SDK 的 Data Stream 协议；自建 SSE 约 100 行，且便于插入"确认卡片""工具时间线"等自定义事件，一期选自建。

---

## 3. 目录与改动点

```
free-ops/
├── backend/
│   ├── config/
│   │   ├── asgi.py                      # 新增
│   │   └── urls.py                      # 挂 /api/assistant/
│   ├── apps/
│   │   ├── assistant/                   # 新增：Agent 运行时
│   │   │   ├── models.py                # 会话/消息/审计/待确认/模型配置
│   │   │   ├── views.py                 # 会话 CRUD、SSE chat、confirm、模型配置
│   │   │   ├── serializers.py
│   │   │   ├── urls.py
│   │   │   ├── auth.py                  # 复用 simplejwt/DRF 认证
│   │   │   ├── agent.py                 # 流式循环 + 工具调用 + 确认
│   │   │   ├── llm.py                   # 读配置 + LiteLLM 调用
│   │   │   ├── prompts.py
│   │   │   ├── tools/
│   │   │   │   ├── base.py              # DjangoClient、截断、脱敏、错误映射
│   │   │   │   ├── cmdb.py              # 6 个 CMDB 工具
│   │   │   │   └── cicd.py             # 7 个 CI/CD 工具
│   │   │   ├── services.py              # 会话、审计、待确认动作
│   │   │   ├── migrations/
│   │   │   └── tests.py
│   │   ├── users/
│   │   │   ├── models.py                # 新增 ProjectMember
│   │   │   └── urls.py / views.py       # 项目成员维护接口
│   │   └── cicd/
│   │       ├── permissions.py           # 新增 IsAdminOrProjectMember
│   │       └── views.py                 # 发布相关 action 换权限类
│   ├── requirements.txt                 # uvicorn / httpx / litellm
│   └── .env                             # 只放非敏感默认值
├── frontend/
│   ├── src/components/AgentChat/        # 抽屉、气泡、工具时间线、确认卡片
│   ├── src/api/assistant.ts
│   ├── src/composables/useAgentChat.ts  # SSE 状态机
│   ├── src/views/ai-agent/models/       # AI 模型配置页（管理员）
│   ├── src/views/ai-agent/capabilities/ # 接入能力展示页
│   ├── src/views/system/projects/       # 项目成员维护（管理员）
│   └── src/router/modules/system/index.ts
└── ecosystem.config.cjs                 # 后端启动命令改 uvicorn，不新增进程
```

---

## 4. 数据模型

### 4.1 模型配置（系统设置）

```python
class AiModelConfig(models.Model):
    name = CharField(64)                  # 展示名，如「DeepSeek 生产」
    provider = CharField(32)              # 目录见 apps/assistant/providers.py（33 家）
    base_url = CharField(255)             # https://api.deepseek.com/v1
    model = CharField(128)                # deepseek-chat / qwen3-max ...
    api_key_encrypted = TextField()      # 本模块自行维护，Fernet 密文落库
    secret_ref = CharField(64)            # 旧版兼容：secret://<id>（新配置不用）
    temperature = FloatField(default=0.2)
    max_tokens = IntegerField(default=2048)
    timeout = IntegerField(default=60)
    extra_params = JSONField(default=dict)  # top_p / api_version / extra_headers 等透传
    is_default = BooleanField(default=False)   # save() 保证同库唯一默认
    enabled = BooleanField(default=True)
    remark = CharField(255, blank=True)
    created_by / created_at / updated_at
```

- 供应商目录集中在 `apps/assistant/providers.py`，分「国内云厂商 / 海外模型服务 / 聚合与网关 / 本地部署」四组；
  `GET /api/assistant/models/providers/` 返回同一份数据，前端据此分组渲染下拉、自动填 Base URL。
- 模型名不预置（各家迭代太快，写死必然过期）：前端「拉取模型」调用
  `POST /api/assistant/models/discover/`，由后端带 Key 请求供应商的 `GET {base_url}/models`，返回当前可用模型 ID；
  供应商不提供该接口（如 Azure 用部署名）或请求失败时，直接手工填写模型名。
- 调用参数分两层：温度、最大输出、超时是独立字段；其余厂商参数走 `extra_params`，调用时合并进 LiteLLM 的 kwargs，
  但 `model`/`messages`/`api_key`/`api_base`/`stream` 等保留键会被忽略，避免配置覆盖调用逻辑。

- API Key 由 AI 模块自行维护（不落密钥管理）：前端明文提交一次，后端用 SECRET_KEY 派生的 Fernet 密钥加密后存 `api_key_encrypted`；接口只回 `has_api_key` / `api_key_masked`（如 `sk-****3456`），永不回显明文。
- 更新时 `api_key` 留空表示不修改；`clear_api_key=true` 清除；旧配置仍可回退读取 `secret://` 引用。
- 读取时 `resolved_api_key()` 解密后交给 LiteLLM；更换 SECRET_KEY 会导致旧 Key 无法解密，需要重新填写。
- 若一个配置都没有或全部停用：聊天入口直接提示"请先在系统设置 → AI 模型 中配置模型"，不发请求。

### 4.2 项目成员

```python
class ProjectMember(models.Model):
    project = ForeignKey("cmdb.AssetInstance", on_delete=CASCADE, related_name="members")
    user = ForeignKey(settings.AUTH_USER_MODEL, on_delete=CASCADE, related_name="project_memberships")
    can_release = BooleanField(default=True)   # 预留：可只看不发
    created_by / created_at
    # unique(project, user)
```

- 只允许绑定 `model.code == "project"` 的实例（`clean()` 校验）。
- 目前 CMDB 的 `project.owner` 是自由文本姓名，不能作为权限依据，所以单独建关系表，不猜。
- 管理入口：系统管理 → 项目成员（管理员），按 CMDB 项目实例选人；接口 `/api/project-members/`。

### 4.3 Agent 运行时表

```sql
assistant_session(id, user_id, title, created_at, updated_at, archived)
assistant_message(id, session_id, role, content jsonb, created_at)
assistant_tool_call(id, session_id, message_id, tool_name, args jsonb,
                    args_hash, ok, result_summary, error, latency_ms, created_at)
assistant_pending_action(id, session_id, user_id, tool_name, payload jsonb,
                         status, created_at, expires_at, confirmed_at, result jsonb)
```

会话状态由业务表持久化；确认动作落 `assistant_pending_action`。

---

## 5. 工具契约

### 5.1 通用约定

- 工具走 `DjangoClient`：`base_url=http://127.0.0.1:8010`，带当前用户 JWT，超时 20s。
- 返回给 LLM 前做**裁剪**：列表最多 20 行、文本单条 500 字、总量 ≤ 12k 字符；超出附 `truncated: true` 和总数。
- 错误统一 `{ok:false, code, message}`；403 提示"当前账号无权限"，401 提示"登录已过期"。
- **密钥类字段永不回传**：`password` 字段、`release-records/{id}/deploy-context/`、`env_vars` 的值一律剔除或打码。

### 5.2 CMDB 工具

| 工具 | 入参 | 调用的接口 | 说明 |
|---|---|---|---|
| `cmdb_list_models` | `keyword?` | `GET /api/cmdb/models/` | 返回 `code/name/instance_count/subscribed`，供模型规划；不返回全部字段 |
| `cmdb_describe_model` | `model_code` | `GET /api/cmdb/models/`（过滤） | 返回字段：`code/name/field_type/required/options/ref_model_code/group` |
| `cmdb_query_instances` | `model_code, keyword?, filters?, query?, page=1, page_size<=50` | `GET /api/cmdb/instances/?model=<code>` | `filters` 是扁平 `{field: value}`；复杂条件走 `query` JSON（≤20 条）；`keyword` 映射 `search`（只搜 name） |
| `cmdb_get_instance` | `instance_id` | `GET /api/cmdb/instances/{id}/` | 含 `ref_display`，用于把 ref 字段显示成中文名 |
| `cmdb_instance_relations` | `instance_id, direction?` | `GET /api/cmdb/instances/{id}/relations/` | 出入向都返回；direction 在工具层过滤 |
| `cmdb_relation_graph` | `instance_id, depth<=2, max_nodes<=30` | 组合调用上一条 | BFS 遍历，返回 `nodes[]/edges[]`，供前端画图；超限截断并提示 |

**已知坑（写进工具层，不交给模型判断）**：

- `instances` 的 `model` 只认 **code**；`fields`/`field-groups` 只认数字 id → 工具只暴露 code，内部查 id。
- 扁平过滤 char 是 `icontains`（不等值）；要精确/比较/取反必须用 `query`。
- 扁平过滤 bool 传 `true` 会抛异常 → 工具层把布尔统一转成 `query`。
- `ordering` 实际不生效，结果固定 `-id`。
- `ref` 字段和 `InstanceRelation` 是两套数据，讲"关联"时要判断用户问的是哪个。

### 5.3 CI/CD 工具

| 工具 | 入参 | 调用的接口 | 说明 |
|---|---|---|---|
| `cicd_list_apps` | `search?, release_type?, dev_stage?, page?` | `GET /api/cicd/app-configs/` | 名称/项目/系统模糊搜；返回 id/name/project/system/release_type |
| `cicd_get_app` | `app_id` | `GET /api/cicd/app-configs/{id}/detail-config/` | 返回部署配置摘要；`env_vars` 只给 key 不给 value |
| `cicd_list_git_refs` | `app_id` | `GET /api/cicd/app-configs/{id}/git-refs/` | 分支/标签/commit 前 8 位 |
| `cicd_list_release_plans` | `app_id, origin?, env?, status?` | `GET /api/cicd/release-plans/` | 优先复用 draft 计划；提示 `-初始化` 后缀的是自动计划 |
| `cicd_release_history` | `app_id?, origin?, env?, action?, status?, since?, page?` | `GET /api/cicd/release-records/` | 列表会顺带刷新进行中的记录（有 Jenkins 请求），工具层加 5s 超时与降级 |
| `cicd_get_release` | `record_id` | `GET /api/cicd/release-records/{id}/` | 记录本身 |
| `cicd_release_log` | `record_id, start=0` | `GET /api/cicd/release-records/{id}/log/` | 增量日志，单次最多 20KB |
| `cicd_prepare_release` | `app_id, origin, env, action, tag_branch?, deploy_hosts?` | 只读组合 | 见下 |
| `cicd_execute_release` | `action_id`（预览令牌） | `POST /api/cicd/release-plans/{id}/execute/` | 只能执行已确认的预览，参数由服务端持有 |

#### prepare_release 的职责（把后端没有的 preflight 补在工具层）

1. 校验 `action ∈ {build, release, back}`。
2. `env == "prod"` 且 `action == release` 时，必须存在同计划的成功 build 记录，否则直接告知"生产发布会失败，请先构建"。
3. `release_type == server` 的 release/back 必须给出非空 `deploy_hosts`；默认从 `detail-config.deploy_configs[].deploy_targets` 取候选展示给用户选。
4. 优先复用同 `app/origin/env` 的 draft 计划；没有再提示"将新建计划"。
5. 返回结构化预览：

```json
{
  "ok": true,
  "app": "order-api", "env": "test", "action": "release",
  "plan_id": 12, "plan_will_be_created": false,
  "tag_branch": "origin/master",
  "deploy_hosts": [{"resource": "vm", "value": "vm-001", "label": "app-01"}],
  "warnings": ["该环境最近一次发布失败：2026-11-20 14:03"],
  "action_id": "预留给确认接口的签名令牌"
}
```

前端确认后调 `cicd_execute_release(action_id)`；服务端取出 payload 执行，**不信任模型重新生成的参数**。

#### 发布动作的硬约束（沿用后端行为，工具层要提前说明）

- `env` 必须是字面量 `prod` 才触发生产约束（不是 `production`）。
- `execute` 没有幂等：重复调用会重复触发构建 → `action_id` 一次有效、执行后作废。
- 写接口要求"管理员或项目成员"（见第 6 节新权限类）；无权限时返回可读提示而不是堆栈。
- `deploy-context` 含对象存储密钥，**不进工具集**。

---

## 6. 权限改造：项目成员可发布

### 6.1 现状

- `ReleasePlanViewSet.get_permissions`（`backend/apps/cicd/views.py:1124`）只放行 `list/retrieve`，`create`、`execute` 全是 `IsAdminUser`。
- `ReleaseRecordViewSet.get_permissions`（`views.py:1201`）白名单 `list/retrieve/log/deploy_context/history`，`cancel`、`refresh` 为 `IsAdminUser`。
- 代码里没有"项目成员"概念：`project.owner` 是文本姓名，`Role.menu_codes` 只管菜单。

### 6.2 改造点

1. 新增 `apps/users/models.py::ProjectMember`（第 4.2 节）+ migration。
2. 新增 `backend/apps/cicd/permissions.py::IsAdminOrProjectMember`：
   - `has_permission`：`is_superuser`/`is_staff` 直接放行；`create` 时从 `request.data["app"]` 解析 `AppConfig.project` → CMDB project 实例 → 查成员；解析失败按拒绝处理。
   - `has_object_permission`：`ReleasePlan → app.project`、`ReleaseRecord → plan.app.project`、`AppDeployConfig → app.project`，复用同一判断。
   - 项目实例解析复用 `apps/cicd/services.py` 的 `resolve_resource_model("project") + find_instance_by_value(...)`，并用 `name_field` 兜底。
3. 只挂到发布相关 action，admin 行为不变：
   - `ReleasePlanViewSet`：`create`、`execute` → `[IsAdminUser() | IsAdminOrProjectMember()]`；`update/destroy` 仍是 `IsAdminUser`（避免成员改他人计划）。
   - `ReleaseRecordViewSet`：`cancel`、`refresh` 同上；读接口保持 `IsAuthenticated`。
   - `AppDeployConfigViewSet.build` 可选放宽；`provision` 继续 admin。
4. 管理入口：`/api/project-members/`（GET/POST/DELETE，写操作用 `IsAdminUser`），前端"系统管理 → 项目成员"页维护。

### 6.3 测试

- admin 原有行为不变；
- 项目成员可 `create/execute/cancel/refresh`；
- 同项目非成员 403；
- 解析不到项目实例时非 admin 拒绝；
- Agent 走同一权限类，错误信息可读。

> 顺带收紧：`deploy_context` 目前任何登录用户可读且含对象存储 `secret_key`，建议改为项目成员/触发人可见（与本次改造同一批做）。

---

## 7. Agent 编排

### 7.1 图结构

```
entry → agent ─┬─(有 tool_calls)──→ tools → agent
               ├─(需要确认)──────→ confirm ──interrupt──→ (前端确认) → tools
               └─(无 tool_calls)──→ respond → END
```

- `agent` 节点：system prompt + 历史消息 + 工具定义，调 LiteLLM（模型配置来自 `AiModelConfig` 默认项，缓存 60s）。
- `tools` 节点：并发执行只读工具（最多 4 并发），写工具只允许单步。
- `prepare` 之后：循环检测到 `action_id` 即停止，前端收到 `confirm` 事件；用户确认后 `/actions/{id}/confirm/` 按服务端保存的参数执行，继续输出结果。
- 循环上限 8 步，超出直接返回"信息较多，请缩小范围"。

### 7.2 System prompt 要点

- 中文回答，先给结论，再给明细表；数字/时间必须来自工具结果，不许编。
- 查资产前先 `cmdb_list_models` / `cmdb_describe_model`，不要猜字段名；不确定模型 code 时先列模型。
- 展示实例用 `display_name`，同时保留 id 便于追问。
- 发布相关：先 `prepare`，把应用/环境/动作/版本/主机列清楚，等用户点确认；**任何情况下不得自动确认**。
- 风险提示：生产发布、回退、批量主机必须二次说明。
- 工具报错原样转述关键信息（403/400 的中文 message），不要重试写操作。
- 不输出密钥、token、文件路径、内部 URL。

### 7.3 多轮与上下文

- 会话保存最近 20 条消息（超出做摘要），工具结果只保留摘要进上下文。
- `session_id` 由前端持有；服务端校验 `user_id` 归属，防止越权读别人的会话。

---

## 8. 后端接口（`/api/assistant/`）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/assistant/models/` | 模型配置列表（管理员） |
| GET | `/api/assistant/models/providers/` | 供应商目录（分组、默认地址、是否必需 Key） |
| POST | `/api/assistant/models/discover/` | 带 Key 请求供应商 `/models`，返回当前模型 ID 列表 |
| POST/PATCH/DELETE | `/api/assistant/models/{id}/` | 维护模型（管理员） |
| POST | `/api/assistant/models/{id}/test/` | 测试连接：返回 `{ok, latency_ms, model}`，不返回密钥 |
| GET | `/api/assistant/health/` | 存活/依赖检查（DB、Django、默认模型） |
| POST | `/api/assistant/sessions/` | 新建会话 |
| GET | `/api/assistant/sessions/` | 我的会话列表（分页） |
| GET | `/api/assistant/sessions/{id}/messages/` | 历史消息（校验归属） |
| DELETE | `/api/assistant/sessions/{id}/` | 归档会话 |
| POST | `/api/assistant/sessions/{id}/chat/` | **SSE 流式对话**（Django async view） |
| POST | `/api/assistant/actions/{action_id}/confirm/` | 确认/取消，SSE 继续输出 |
| POST | `/api/assistant/feedback/` | 点赞/点踩（可选） |

鉴权：手动复用 DRF `JWTAuthentication` / `ApiKeyAuthentication`。SSE 用 `StreamingHttpResponse`，事件格式：

```
event: meta        {session_id, message_id}
event: delta       {text}
event: tool        {call_id, name, title, args_summary, status:"running"}
event: tool_result {call_id, ok, summary}
event: confirm     {action_id, title, details:[{label,value}], warnings:[]}
event: done        {message_id, usage:{prompt_tokens, completion_tokens}}
event: error       {code, message}
```

---

## 9. 前端设计

### 9.1 聊天入口

- 全局右下角悬浮按钮（`ri:sparkling-line`），挂在 `layout/index.vue` 的 `app-main` 内，登录后所有页面可用。
- 点击打开右侧 `n-drawer`（宽 480，移动端全屏），不做独立菜单页。
- 抽屉头部：会话切换（下拉）+ 新建 + 清空；底部：多行输入框（Enter 发送、Shift+Enter 换行）+ 停止生成按钮。
- 没有可用模型配置时，抽屉内显示引导："请先在系统设置 → AI 模型 中配置模型"，并提供管理员跳转链接。

### 9.2 消息渲染

| 类型 | 展示 |
|---|---|
| 用户 | 右对齐气泡 |
| 助手 | 左对齐，markdown 渲染（表格、代码块、链接），流式追加 |
| 工具过程 | 折叠时间线：`已查询 云主机` + 耗时 + 展开看参数摘要（**不展示原始 JSON**，必要时"查看详情"） |
| 确认卡片 | 标题 + 关键字段（应用/环境/动作/版本/主机）+ 风险提示 + `确认执行` / `取消` |
| 关系图 | 一期用"节点列表 + 关系行"表格；二期再上 echarts graph |
| 错误 | 卡片内提示 + 重试按钮（401 自动刷新 token 重试一次） |

### 9.3 系统设置：AI 模型页（管理员）

- 独立侧边栏分组「AI Agent」（`/ai-agent`，归 system 模块），包含「接入能力」和「AI 模型」两页；
  AI 模型路由 `/ai-agent/models`，name `SystemAssistantModels`，`meta.roles: ["admin"]`。
- 参考现有 `views/monitor/datasources` 的"列表 + 表单 + 测试连接"结构；API Key 用密码框直接填写，编辑时留空表示不修改，列表只显示掩码。
- 字段：名称、供应商（33 家分组下拉）、Base URL、模型名（可实时拉取或手工填写）、API Key（本模块加密保存）、temperature、max_tokens、超时、高级参数（JSON）、设为默认、启用、备注。
- 切换供应商会带出该厂商的默认 Base URL，仍可手工改写；模型名以供应商实际返回为准，不内置列表；本地部署类供应商 API Key 可留空。
- 列表展示：名称、供应商、模型、地址、默认标记、启用状态、最近测试结果；操作：测试连接、编辑、删除。
- 保存时后端校验 `base_url`、`model` 非空；Azure OpenAI 必须提供 `extra_params.api_version`；同一时刻仅一个默认。

### 9.4 系统设置：项目成员页（管理员）

- 路由 `/system/projects`（或 `/system/project-members`），列表按 CMDB 项目分组展示成员。
- 支持按项目搜索、批量添加成员、移除、切换"可发布"。
- 数据接口 `/api/project-members/`，项目下拉复用 CMDB 实例查询（`model=project`）。

### 9.5 交互细节

- 发送时禁用输入、展示"思考中"三点动画；支持中断（AbortController）。
- 快捷指令 chips：`查项目资产`、`查关联关系`、`最近发布`、`发布到测试`。
- 自动滚动到底部，用户上滑时暂停自动滚动。
- 会话草稿存 localStorage（按 session_id）。
- 所有请求走现有 axios/http 封装拿 token；SSE 用 fetch + `ReadableStream`，401 刷新后重连一次。

### 9.6 前端文件

```
src/components/AgentChat/index.vue        # 抽屉 + 全局按钮
src/components/AgentChat/MessageList.vue
src/components/AgentChat/MessageItem.vue
src/components/AgentChat/ToolTimeline.vue
src/components/AgentChat/ConfirmCard.vue
src/components/AgentChat/Composer.vue
src/composables/useAgentChat.ts           # SSE 解析、状态机、重试
src/api/assistant.ts                      # 会话/模型配置接口
src/views/ai-agent/models/index.vue      # AI 模型配置
src/views/ai-agent/capabilities/index.vue # 接入能力
src/views/system/projects/index.vue       # 项目成员
```

---

## 10. 安全与审计

| 风险 | 措施 |
|---|---|
| 越权 | Agent 与网页端同权；工具带用户 JWT；会话按 `user_id` 隔离 |
| 误发布 | 预览 + 确认两段式；`action_id` 服务端签名、10 分钟过期、一次有效；禁止自动确认 |
| 重复发布 | `action_id` 消费即失效；工具层记录最近 60s 内相同参数的动作并提示 |
| 参数被模型篡改 | 确认阶段只传 `action_id`，payload 在服务端 |
| 密钥泄漏 | 模型 API Key 用 SECRET_KEY 派生密钥做 Fernet 加密后落库，接口只回掩码；`password`、`env_vars` 值、`deploy-context` 不进工具与日志 |
| Prompt 注入 | 工具结果按"数据"处理；工具入参 Pydantic 校验；不提供任意 URL 抓取、不执行用户给的 shell/SQL |
| 刷接口 | 每用户 30 次/分钟、同时 1 个生成任务；工具步数上限 8 |
| 审计 | `assistant_tool_call` 记录每次调用；`assistant_pending_action` 记录确认人/时间/结果；密钥访问走 `SecretAccessLog` |
| 模型数据外发 | 模型地址由管理员在系统设置维护，可指向内网 vLLM；README 标注数据边界 |
| 单进程互相影响 | uvicorn 多 worker；SSE 设生成上限与超时（默认 120s）；异常隔离，不拖垮 API |

---

## 11. 配置与部署

### 11.1 后端启动（同端口）

新增 `backend/config/asgi.py`：

```python
import os
from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
application = get_asgi_application()
```

`ecosystem.config.cjs` 的 `free-ops-backend` 改为：

```js
{
  name: 'free-ops-backend',
  script: '/usr/bin/bash',
  args: ['-c', '.venv/bin/uvicorn config.asgi:application --host 0.0.0.0 --port 8010 --workers 2'],
  cwd: '/home/free/code/free-ops/backend',
  interpreter: 'none',
  autorestart: true,
  watch: ['./apps', './config'],
  watch_delay: 1000,
  max_memory_restart: '1G'
}
```

- 不新增 pm2 应用，不新增端口；前端 `/api` 代理不变。
- `requirements.txt` 增加：`uvicorn[standard]`、`httpx`、`litellm`（LangGraph 留到替换编排时再加）。
- 本地开发若想保留 `runserver`，可用 `python manage.py runserver`（Django 5 能跑 async 视图），但**SSE 长连接建议用 uvicorn**，验收以 uvicorn 为准。

### 11.2 非敏感配置（backend/.env）

```ini
ASSISTANT_ENABLED=1
ASSISTANT_MAX_STEPS=8
ASSISTANT_TOOL_TIMEOUT=20
ASSISTANT_ACTION_TTL=600
ASSISTANT_STREAM_TIMEOUT=120
```

模型地址/模型名/API Key 全部在"系统设置 → AI 模型"里维护，不写 env。

### 11.3 迁移与初始化

- `manage.py makemigrations assistant users && migrate`。
- 首次进入"AI 模型"页新建一条配置，点"测试连接"通过后设为默认。
- 首次使用发布能力前，管理员在"项目成员"页把成员加到对应项目。

---

## 12. 排期（3 周，1 人全职）

| 周 | 天 | 交付 |
|---|---|---|
| W1 | D1–D2 | ASGI 切换、`apps.assistant` 骨架、JWT 鉴权、SSE 管道、会话/消息/审计表、健康检查 |
| W1 | D3–D4 | 模型配置模型 + `/api/assistant/models/` + 测试连接；LiteLLM + 异步工具循环；6 个 CMDB 工具 + 单测 |
| W1 | D5 | 系统设置 → AI 模型页；前端抽屉、流式渲染、markdown、工具时间线；内网 demo（只读资产问答） |
| W2 | D1–D2 | `cmdb_relation_graph`（BFS + 截断）+ 关系展示；CMDB 提示词调优 |
| W2 | D3–D4 | CI/CD 6 个只读工具：应用、部署配置、git-refs、计划、历史、日志；历史/日志 UI |
| W2 | D5 | 审计 + 限流 + 错误映射（403/401/超时）+ 10 条基准问题回归 |
| W3 | D1–D2 | `ProjectMember` 表 + 项目成员页 + `IsAdminOrProjectMember` 权限类 + 发布接口挂载 + 单测 |
| W3 | D3 | `prepare_release` / `execute_release`、确认卡片、action_id 签名与过期 |
| W3 | D4 | 端到端回归（真实 API + 真实 Jenkins 测试环境）、Playwright 截图核对 |
| W3 | D5 | 演示脚本、README、交接文档；二期（工单/监控/RAG）排期 |

---

## 13. 测试与验收

### 13.1 自动化

- 工具层单测：参数映射、布尔/枚举转换、分页截断、403/401 映射、脱敏。
- 编排测试：用假 LLM（固定 tool_calls）验证图流转与中断恢复。
- 权限测试：admin / 项目成员 / 非成员 三种身份跑 create/execute/cancel/refresh。
- API 测试：会话隔离（A 用户读 B 会话 404）、SSE 事件顺序、action 过期。
- 前端：`vue-tsc` + eslint；Playwright 跑"打开抽屉 → 提问 → 收到流式回复 → 展开工具过程"。

### 13.2 验收标准

1. 问"电商项目下有哪些云主机"，返回真实数据，数量与页面一致，展示 `display_name`。
2. 问某主机"关联了哪些系统"，关系方向正确，能区分"运行于/属于"。
3. 问"order-api 最近 5 次发布"，时间、状态、操作人、耗时与发布记录页一致。
4. 说"把 order-api 发布到 test，用 origin/master"：先出预览卡片，字段完整；点确认后创建 ReleaseRecord 并返回 id；日志可继续查看。
5. **项目成员（非 staff）在成员项目中可完成发布；非成员被拒绝且不产生记录**；admin 行为不变。
6. 系统设置 → AI 模型：可新增/编辑/测试/设默认；接口与日志中不出现 API Key 明文。
7. 所有工具调用可在 `assistant_tool_call` 查到；消息里不出现密码/密钥/内部路径。
8. 首 token 延迟 ≤ 2s（不含模型推理），页面无控制台报错；后端仍只有 `:8010` 一个端口。

---

## 14. 风险与应对

| 风险 | 影响 | 应对 |
|---|---|---|
| 模型工具调用不稳（选错工具/参数） | 答非所问 | 工具描述写清"何时用/不用"，枚举收紧；关键查询加确定性快捷指令；10 条金标用例回归 |
| 发布误操作 | 生产事故 | 预览确认 + 成员校验 + action_id 单次有效；生产强制 build→release |
| 项目成员口径不准 | 该发的人发不了 / 不该发的人能发 | 成员表以 CMDB project 实例为锚；解析失败默认拒绝；先小范围灰度 |
| `release-records` 列表触发 Jenkins 刷新 | 接口慢、超时 | 工具层 5s 超时 + 降级为库内数据并标注"状态可能滞后" |
| CMDB 关系无批量接口 | 图遍历慢 | 一期限 depth≤2、节点≤30；二期加 `POST /api/cmdb/instances/graph/` |
| 单进程被长对话拖慢 | 平台接口变慢 | uvicorn 2–4 worker；SSE 超时；异常隔离；必要时把 `apps.assistant` 拆独立服务 |
| 模型供应商不可用 | 无法对话 | 支持多套配置，默认项失败时提示管理员切换；历史消息不丢 |
| 前端抽屉影响现有页面 | 体验问题 | 全局单实例、按需渲染；移动端全屏；不侵入路由 |

---

## 15. 二期预留

- 工单：`list_categories / create_ticket(确认) / my_tickets / ticket_detail`
- 监控：`overview / query_metric / active_alerts / query_logs`
- RAG：pgvector + bge-m3，索引"CMDB 模型说明、发布规范、运行手册"
- MCP Server：把同一套工具暴露给 Cherry Studio / Claude Desktop
- 可观测：Langfuse 追踪 + 评测集；按周跑回归

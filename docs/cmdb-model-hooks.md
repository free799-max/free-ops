# CMDB 触发器方案

在「模型配置」的「模型关联」右侧新增「触发器」页签。管理员为某个资产模型配置事件触发器后，该模型的实例在新增、更新、删除时，按事件触发 HTTP 接口请求或任务平台模板。每次触发在实例详情的「数据变更」右侧新增「触发记录」页签中查看；「触发器」页签也可按触发器查看模型级执行记录。

## 1. 触发规则

一个模型可配置多条触发器，彼此独立、并发触发。单条触发器的触发条件：

| 配置项 | 说明 |
| --- | --- |
| 触发事件 `events` | 多选：`create`（新增）、`update`（更新）、`delete`（删除）。回退（rollback）按 `update` 事件触发 |
| 触发来源 `sources` | 多选：`manual`（手动 / API 变更，默认）、`sync`（资产同步导入）。默认不含 `sync`，避免定时同步批量写入引发请求风暴或外部系统回写循环 |
| 监听字段 `watch_fields` | 仅对 `update` 生效：字段编码数组，至少一个字段实际变化才触发；留空表示任意字段变化均触发。无实际变化的保存不触发更新触发器 |
| 触发条件 `conditions` | 条件数组，全部满足（AND）才触发：`{field, op, value}`，`op` 支持 `eq/ne/gt/gte/lt/lte/contains/in/empty/not_empty`。判断值为事件后的当前字段值（删除时为删除前快照） |
| 启用开关 `is_active` | 停用后立即不再自动触发；手动重试历史记录不受启用开关限制 |

触发覆盖入口：

- 实例页面新增、编辑、单字段编辑、批量导入、删除、回退（`InstanceViewSet`）。
- 资产同步确认写入（`sync/reconcile.py`），以来源 `sync` 标记，只有勾选 `sync` 来源的触发器才会响应。
- 触发器「测试」按钮：显式指定事件和实例触发一次，忽略 `events/sources/watch_fields/conditions` 过滤，方便调试配置；测试只执行触发器动作，不会修改或删除资产数据。

## 2. 动作类型

### 2.1 请求接口（`http`）

| 参数 | 说明 |
| --- | --- |
| `method` | `GET / POST / PUT / PATCH / DELETE`，默认 `POST` |
| `url` | 请求地址，支持模板变量，必须 `http://` 或 `https://` |
| `headers` | 键值对，键和值均支持模板变量 |
| `body_type` | `json`（默认）或 `raw`。`json` 模式下请求体模板渲染后解析为 JSON，非法 JSON 判定为本次触发失败；`raw` 原样发送文本 |
| `expected_status` | 预期 HTTP 状态码数组；留空默认 `200-299` 为成功，其余为失败 |
| `timeout_seconds` | 单次请求超时秒数，默认 30，范围 5–300 |
| `verify_ssl` | 是否校验 HTTPS 证书，默认开启；自签名内网接口可关闭 |

### 2.2 执行任务（`task`）

调用任务平台现有 `TaskTemplate`（仅支持 `ansible`、`terraform`，不支持 `internal` 内部任务模板，避免内部同步等敏感操作被非预期放大）。

| 参数 | 说明 |
| --- | --- |
| `template` | 任务模板 ID，外键 `SET_NULL`；模板被删除或停用时本次触发记录为失败并写明原因 |
| `action_config.inputs` | 任务运行时参数，字符串值支持模板变量；类型转换沿用 `variable_schema`（数字、布尔自动规整，敏感变量仍需 `secret://` 引用） |
| `action_config.target_hosts` | 可选执行目标数组 `[{resource, value, label}]`；前端表单不再提供执行目标配置（默认 `[]`）。触发器任务允许空目标入队，Ansible 在空目标时写入本机清单（`localhost`、`ansible_connection: local`）在本机执行，远端主机信息可通过 `inputs` 传参；手动执行/定时任务仍要求 Ansible 目标非空 |
| `action_config.mode` | `apply`（默认）或 `plan` |

## 3. 模板变量与密钥引用

模板语法与任务平台一致，复用 `apps.task.services.variables.render_text`（Jinja2 + `${变量}` 兜底）：

| 变量 | 含义 |
| --- | --- |
| `{{ event }}` | `create` / `update` / `delete` |
| `{{ instance_id }}` | 实例 ID（删除时保留删除前 ID） |
| `{{ model_code }}` / `{{ model_name }}` | 模型编码 / 名称 |
| `{{ display_name }}` | 实例展示名快照 |
| `{{ operator }}` | 触发操作人用户名（系统同步无操作人时为空串） |
| `{{ data.字段编码 }}` | 当前字段值（新增/更新为变更后值，删除为快照） |
| `{{ before.字段编码 }}` | 本次变更字段的旧值（仅 update 有值） |
| `{{ changes \| quote }}` | 本次字段差异列表（JSON 字符串），元素为 `{field, field_name, old, new}` |
| `{{ data \| quote }}` | 全部字段快照转 JSON 字符串 |

对象或数组嵌入 JSON 文本时使用 `quote` 过滤器（`json.dumps`），避免 Python 单引号导致 JSON 解析失败。渲染时未知变量按 `StrictUndefined` 报错并记入执行记录 `error`，不会静默发出空参数请求。

敏感值（Token、密码、签名密钥）不直接写明文，引用密钥库 `secret://<id>`：URL、请求头、请求体、任务参数中的字符串里出现的 `secret://<id>` 会在 Worker 执行时解密（支持 `Bearer secret://12` 内嵌写法），并写入密钥使用审计（`SecretAccessLog`）。响应日志、响应落库文本和任务日志都会用解出的明文做脱敏替换；接口返回给前端时，`Authorization`、`Cookie`、`Token`、`Api-Key` 等敏感请求头值一律遮盖为 `***`。

## 4. 执行架构与事务边界

不在 CMDB 请求线程里发外部 HTTP 请求或跑 Ansible：

1. 业务写库在 `transaction.atomic()` 内完成，`dispatch_hook_event` 先按启用状态、事件、来源、监听字段、条件做内存匹配；无匹配触发器零额外开销。
2. 匹配到的执行通过 `transaction.on_commit` 注册回调，**事务提交后才入队**；业务回滚不会触发触发器，Worker 也不会读到未提交数据。
3. `on_commit` 回调里只做模板渲染、写 `HookExecution` 记录和创建 `TaskRun`（纯本地数据库操作），捕获所有异常写进 `HookExecution.error`，绝不影响已提交的 CMDB 响应。
4. 两类动作的执行载体：
   - `http`：创建 `TaskRun(pool="hook", engine="cmdb_hook", template=None)`，进入独立的 `hook` 工作池，由通用 `task_worker` 领取。独立工作池避免慢 Webhook 占用默认自动化池并发，工作池可独立暂停或限流。`runner.execute_run` 分发到 `cmdb.hooks.executor.execute_http_hook`，复用租约、心跳、取消（`cancel_requested`）、租约过期回收和 `RunLogger` 任务日志。请求前后检查取消标记，完成时在租约仍有效的前提下原子收尾，不覆盖外部已取消状态。
   - `task`：调用 `queue.create_run(..., trigger_type="hook")` 直接生成目标模板的 `TaskRun`，进入 `default` 工作池走原生 Ansible/Terraform 执行链路，完整复用任务平台执行详情、日志、取消与重试。
5. 状态同步：Worker 直接回写 `http` 执行结果（响应码、截断并脱敏后的响应正文、耗时、错误）；`task` 执行状态及孤儿任务状态（如 Worker 掉线被租约回收标记失败、任务被外部取消）在查询 `HookExecution` 时批量比对关联 `TaskRun` 惰性同步回表，保证页面看到的状态与任务平台一致且无需额外轮询进程。

## 5. 数据模型与删除保留

`ModelHook` 归属 `AssetModel`（`CASCADE`），记录名称、动作类型、事件、来源、监听字段、条件、动作配置 `action_config`、任务模板 `template`、超时、排序和启用状态。

`HookExecution` 为执行记录表：

- `hook` 用 `SET_NULL` + `hook_name` 快照：删除触发器配置后历史记录仍保留名称。
- `instance_id` 用普通 `BigIntegerField`（不加外键约束）+ `instance_label` 快照：**删除实例后 `delete` 触发器日志不会因子记录外键置空而丢失实例标识**，便于审计追溯；实例详情只查未删除实例自身的记录。
- `context_snapshot` 保存触发时 `data` 与 `changes`；`request_data` 保存渲染后的请求/任务参数快照。重试沿用原参数快照生成新记录（`retry_of` 关联原记录，`source="retry"`），不重新按当前实例取值，行为与任务平台「重试沿用原输入」一致。
- `task_run` 用 `SET_NULL` 关联执行载体；同时冗余 `status / response_status / response_body / error / duration_ms / started_at / finished_at`，列表查询无需回查外部系统。

## 6. 接口与权限

| 接口 | 权限 | 说明 |
| --- | --- | --- |
| `GET/POST /api/cmdb/hooks/`、`GET/PATCH/DELETE /api/cmdb/hooks/{id}/` | `IsAdminUser` | 触发器配置 CRUD，支持 `?model=<id或code>` 过滤 |
| `POST /api/cmdb/hooks/{id}/test/` | `IsAdminUser` | 测试触发 `{instance_id?, event?}`，默认取模型最近一个实例和首个配置事件，返回 202 与执行记录 |
| `GET /api/cmdb/hook-executions/` | 传 `instance_id` 时校验该模型已订阅（与「数据变更」一致）；否则要求 `IsAdminUser` | 返回 `{total, list}`，支持 `status/event/hook/model` 过滤与 `page/page_size` 分页 |
| `POST /api/cmdb/hook-executions/{id}/retry/` | 管理员或该模型 `can_change`（与「数据变更」回退一致） | 仅终态记录可重试，按快照重新入队并返回新记录 |

任务平台联动：`TaskRun.trigger_type` 新增 `hook`（CMDB 触发器）；`WorkPool` 迁移种子新增 `hook`（标题为「CMDB 触发器」，默认共享节点并发、不限流）。`hook` 池的 `TaskRun` 在任务平台列表默认仅超级管理员可见（沿用非 `default` 池可见性规则）；`task` 动作产生的 `default` 池模板任务按任务平台原有规则可见。

## 7. 前端入口与交互

1. **模型配置 → 触发器**：触发器列表展示名称、动作摘要、事件标签、来源、监听/条件摘要、启用开关、排序与操作（编辑、测试、日志、删除）。新建/编辑弹窗按动作类型切换表单：HTTP 显示方法、URL、请求头键值编辑器（可插入 `secret://`）、Body 类型与编辑器、预期状态码、超时与 SSL 校验；任务显示模板选择（按项目分组）、模式、按 `variable_schema` 预填的变量编辑器。底部提供模板变量说明。测试弹窗选择事件与实例 ID（可留空自动取模型最新一条实例），触发后自动打开该触发器的执行记录抽屉查看实时结果。「日志」打开单个触发器的执行记录抽屉。
2. **资产详情 → 数据变更 → 触发记录**（仅非只读模式显示，与「数据变更」一致）：表格列时间、触发器名称、事件（测试记录附带标记）、动作、状态、结果摘要（HTTP 状态码与耗时 / 任务错误摘要）、操作（详情、重试、任务详情）。存在进行中记录时每 4 秒自动轮询一次，离开页签停止。详情弹窗分区展示请求参数与响应内容/错误堆栈摘要。「任务详情」按钮内嵌打开任务平台 `RunDetailDrawer`（任务动作人人可用其可见记录；`hook` 池记录仅超管可打开）。

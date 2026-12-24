# 任务流（Task Flow）设计与使用说明

## 1. 本期范围与定位

任务流是**任务模块**中的模板编排能力：把多个任务模块的 `TaskTemplate`（创建服务器、注册、添加监控、通知等都是任务模板）组合成有向无环图（DAG），支持：

- 串行、并行分支与汇聚；
- 排他条件分支、延迟节点；
- 节点级参数映射与上游结构化输出传递；
- 失败后终止 / 失败后继续（部分成功）、自动重试、超时、取消；
- 从失败节点断点续跑、整流重跑、调整参数重跑；
- 手动、API、cron 定时触发，实例重叠策略与幂等键防重。

**明确边界：**

- 本期不包含工单触发、审批节点或工单状态回写。
- 不新增权限体系；任务流接口沿用任务模块现有的登录可读、管理员可写规则，内部任务模板仍沿用 `queue.create_run` 的超管限制。
- 所有业务执行节点都是 `type="task"` 且引用 `TaskTemplate.id`；没有另设 `action` 节点层。内部任务仍使用全局共享的内部任务模板，节点参数映射中配置 `module`、`action` 及各参数，后端按现有内部任务规则入队与执行。
- 图语义为一期 DAG，不支持回边循环；自动重试通过节点 `retry` 策略实现。跨节点传递 JSON 输出，不传递各 Worker 本地工作目录中的二进制文件（例如不把 plan 节点的 `tfplan` 交给另一个 apply 节点直接使用）。

---

## 2. 总体架构

```text
TaskFlow（流程草稿：graph / input_schema / output_schema / 运行策略）
  └─ TaskFlowVersion（每次发布生成一条不可变快照，flow.next_version 递增）
       └─ TaskFlowRun（一次流程实例，固定引用 flow_version）
            └─ TaskFlowNodeRun（每个图节点一行运行状态；无循环所以 node_id 唯一）
                 └─ TaskRun（type="task" 节点首次/每次重试各创建一条原生 TaskRun）
                      └─ 现有 WorkPool / task_worker / 租约心跳 / 日志 / 取消链路
```

执行原则：

1. **控制节点不产生 `TaskRun`**：`start`、`condition`、`end` 在流程推进事务中直接完成，`delay` 写 `wake_at` 后在到期轮询中唤醒。
2. **业务节点一定产生原生 `TaskRun`**：`TaskRun.trigger_type = "flow"`，记录 `flow_node_run` 与 `flow_attempt`，沿用模板自身的工作池（普通代码模板进 `default`；内部任务按注册 handler 的 `pool`）、并发键、目标校验与执行器。
3. **流程推进不占 Worker 名额**：`advance_flow` 只做本地数据库事务，不运行 Ansible/Terraform/HTTP/Git 等外部调用。
4. **事件快路径 + 调度器对账兜底**：
   - `start_flow` 在创建事务提交后同步执行一次 `safe_advance_flow` 派发首批节点。
   - `queue.finish_run` 实际完成任务、`queue.request_cancel` 使任务立即取消时，注册 `transaction.on_commit` 回调触发 `safe_advance_flow`；回调内全捕获异常并记日志，不影响已提交的子任务结果。
   - `run_schedules`（默认每 5 秒）除 `process_due` 和 `periodic.schedule` 外新增执行 `flow_engine.process_due`，处理重叠排队提升、重试/延迟唤醒、超时和活动实例对账。对账直接读取子 `TaskRun.status`，即使漏掉回调也能收敛。

---

## 3. 数据模型与迁移

迁移文件：`backend/apps/task/migrations/0012_task_flow.py`（已在本地开发库执行）。

### 3.1 `TaskFlow`（逻辑定义与草稿）

| 字段 | 说明 |
| --- | --- |
| `project` | FK `TaskProject`，`CASCADE`；`code` 与 `name` 在项目内分别唯一 |
| `code` / `name` / `description` | 编码（可留空自动生成 `flow_<hex>`）、名称、说明 |
| `graph` | 当前草稿图 JSON：`{nodes, edges}` |
| `input_schema` | 流程输入变量定义，格式同模板 `variable_schema` |
| `output_schema` | 流程最终输出映射 `{输出名: 绑定表达式}` |
| `enabled` | 停用后禁止新建实例；停用前已创建（含 `queued` 排队与 `running`）的实例继续跑完 |
| `overlap_policy` | `parallel`（默认）/ `skip` / `queue` / `cancel_previous` |
| `overlap_key` | 重叠分组键模板，留空默认 `task-flow:{{ flow.id }}` |
| `max_parallel_nodes` | 单次实例同时处于 `queued/running` 的最大执行节点数，默认 10，范围 1–50 |
| `timeout_seconds` | 整个流程运行超时秒数，默认 3600，0 表示不限时（从实际转为 `running` 起算） |
| `cancel_running_on_failure` | 节点失败触发 `stop` 时是否同时对在途子任务请求取消，默认 `False` |
| `published_version` | 当前发布版本 FK（`SET_NULL`）；新建实例默认取它 |
| `next_version` | 下一次发布使用的版本号，初始 1，发布时自增 |
| `created_by` 与时间戳 | 审计字段 |

有执行实例的流程禁止物理删除（`PROTECT` + 视图层拦截），只能停用。

### 3.2 `TaskFlowVersion`（不可变发布快照）

字段：`flow`、`version`、`description`、`graph`、`input_schema`、`output_schema`、`graph_hash`、`published_by`、`published_at`、`created_at`。

- `unique(flow, version)`；每次发布创建新行，并将旧 `published_version` 指针切到新版本，历史版本行不原地修改。
- `TaskFlowRun` 固定外键引用 `flow_version`（`PROTECT`），发布新版本或修改模板草稿不会改变正在运行的实例拓扑。
- 节点代码版本仍遵循任务平台模板机制：节点配置了 `ref` 覆盖则使用该值，否则用模板 `ref`；分支代码在具体子任务准备阶段解析为 commit SHA 并记录在子 `TaskRun.commit_sha`。需要严格冻结代码时在节点 `ref` 或模板中配置固定 Tag/Commit。

### 3.3 `TaskFlowRun`（流程实例）

- 状态 `status`：`queued`（因重叠策略等待启动）/ `running` / `success` / `partial_success` / `failed` / `canceled` / `timeout`。
- 停机原因 `stop_reason`：`""` / `failed` / `timeout` / `cancel`。非空表示已停止派发新节点和重试，正在等在途子任务真实终态后收口；首个非空原因优先保留（用户显式点击「取消任务流」设为 `cancel`）。前端在 `status="running"` 且 `stop_reason` 非空时显示「收尾中/取消中」。
- 业务与审计：`flow`、`flow_version`、`flow_name`、`version` 快照、`trigger_type`（`manual/api/schedule`）、`triggered_by`、`inputs`（敏感值仅允许 `secret://`）、`outputs`、`overlap_key`、`overlap_policy`、重叠/超时/并行/取消策略快照、`available_at`、`deadline_at`、`retry_of`、`error`、时间字段。
- 幂等：`idempotency_key` 非空时数据库部分唯一约束；`request_hash` 记录 `{flow, version, inputs}` 的 SHA256，同键不同载荷返回 400。

### 3.4 `TaskFlowNodeRun`（节点实例）

- `unique(flow_run, node_id)`。
- `status`：`pending`（待调度）/ `waiting`（延迟中）/ `retry_wait`（重试等待）/ `queued` / `running` / `success` / `failed` / `timeout` / `canceled` / `skipped`。
- `config`：图节点配置快照；`resolved_inputs`、`resolved_targets`：首次派发时解析并校验的参数与目标主机（后续自动重试沿用同一快照，其中 `secret://` 在每次子任务执行时重新解析密钥值）。
- `outputs`：最近一次子任务 `summary.outputs` 的非敏感结果；`attempt`：已发起尝试次数；`wake_at`：延迟或重试唤醒时间。
- `reused_from`：断点续跑时复用了上一个实例的哪个节点；`error` 与时间字段。
- API 节点数据额外附带 `task_run`（当前尝试或复用来源的子 `TaskRun` 脱敏详情及 outputs）和 `attempts`（最近 10 次尝试摘要列表）。

### 3.5 现有表扩展

- `TaskTemplate`：新增 `output_schema` JSON 数组（默认 `[]`）；`concurrency_key` 支持 Jinja/`${}` 变量模板说明。
- `TaskRun`：
  - `flow_node_run`（可空 FK，`SET_NULL`）与 `flow_attempt`（默认 1），部分唯一约束 `(flow_node_run, flow_attempt)`（条件 `flow_node_run IS NOT NULL`）从数据库层防止同一尝试重复建行；
  - `concurrency_key`：入队时解析后的最终并发键；
  - `timeout_seconds`：节点超时覆盖；
  - `trigger_type` 新增 `"flow"`。
- `TaskSchedule`：`template` 改可空，新增 `flow` 可空外键，`CheckConstraint(task_schedule_one_target)` 强制二者恰好一个非空；`overlap_policy` 增加 `"parallel"` 选项。`input_overrides` 在任务流计划中作为流程输入。

---

## 4. 图结构与节点配置

后端保存草稿和发布时会规范化图：只保留业务字段、节点 `position` 和连线必要字段，剔除 `selected` 等画布瞬时 UI 状态。连线默认 `type="custom"` 以使用前端自定义连线组件。

### 4.1 节点类型与 `data` 字段

| `type` | 说明与字段 |
| --- | --- |
| `start` | 有且仅有 1 个，`data: {label}`；无入线 |
| `task` | 业务节点：`label, template_id, template_name, mode(apply/plan，默认 apply), ref(可选覆盖), inputs(参数绑定字典), target_hosts(静态数组或 from 绑定，默认 []), timeout_seconds(可选), concurrency_key(可选模板字符串), retry({max_attempts, interval_seconds}), on_failure(stop/continue，默认 stop)` |
| `condition` | 排他分支：`label, branches: [{target, label?, when?, default?}]`；分支按数组顺序匹配非默认项，默认项兜底；必须恰好 1 个 `default`；分支 `target` 集合必须与该节点出线目标集合一一对应 |
| `delay` | 延迟：`label, seconds`（1–86400 秒） |
| `end` | 有且仅有 1 个，`data: {label}`；无出线 |

`retry.max_attempts` 是**包含首次在内的最大尝试次数**，范围 1–10，默认 1（不自动重试）；`interval_seconds` 范围 0–3600，默认 30。只有子任务 `failed` / `timeout` 触发自动重试，`canceled` 不自动重试。每次重试新建 `TaskRun` 并设置 `retry_of` 指向该节点上一次尝试的 `TaskRun`。

> 内部任务节点使用 `template_id = 共享内部模板 ID`，`inputs` 中放 `module`、`action` 固定值绑定与操作参数。因共享内部模板有严格参数约束（例如 `AssetSync` 要求参数集合精确等于其声明），参数映射不要混入多余字段；内部任务 `mode` 必须为 `apply`、`ref`/`target_hosts` 保持空。画布上的「注册模板」「通知模板」若已是普通 Ansible/Terraform 任务模板，直接选择其模板 ID 即可。

### 4.2 草稿校验 vs 发布/启动校验

- **保存草稿**（`POST/PATCH /api/task/flows/`）允许节点还没配完模板或映射未完成，但检查基本格式：合法节点类型、ID 格式/唯一、连线端点存在、不自连、同对节点不重复连线、DAG 无环、参数绑定和条件格式合法。
- **发布**（`/publish/`）和**启动实例**（`start_flow`）执行严格校验：
  - 唯一 `start`、唯一 `end`；`start` 无入线、`end` 无出线；图无环。
  - 所有节点都能从 `start` 到达，且所有节点都有路径到达 `end`（无孤立分支；唯一 `end` 成功时其所有祖先都已终态）。
  - `condition` 有且仅有 1 个默认分支，非默认分支条件合法，分支目标与出线目标集合一致。
  - `task` 引用的模板存在；内部模板节点只能用 `apply`；Ansible 静态 `target_hosts` 数组不能为空（使用上游目标绑定时运行时校验非空与权限）。
  - **数据引用必须引用祖先节点的已完成数据**：`inputs`、`target_hosts`、条件中的 `nodes.X...` 引用要求节点 `X` 是目标节点的图上前驱祖先（存在有向路径 `X → ... → 目标节点`），否则报错并提示补连线；不会引用尚未完成的并行兄弟输出。
  - 上游模板若配置了非空 `output_schema`，被引用的输出 key 必须在其中声明；未配置 `output_schema` 时允许按运行时非敏感输出引用（运行时解析不到再报错）。
  - 流程 `input_schema` 中未声明的启动输入键会被拒绝；敏感变量（`sensitive=true` 或 `type=secret`）的值必须是 `secret://` 引用。类型为 `cmdb` 的变量仍沿用底层校验不支持，请先用字符串传标识。

---

## 5. 参数绑定、条件与上下文

### 5.1 三种绑定对象（保留类型，递归嵌套）

- `{"literal": <任意 JSON 值>}`：固定值（保留数字/布尔/对象/数组类型）。普通业务字典若恰好含 `from` 等键，用 `literal` 包裹避免被识别为绑定。
- `{"from": "<点路径>", "optional": false}`：引用上下文原始类型值。路径不存在时默认报错（节点记失败或走重试/失败策略），不会把 `None` 静默传给下游；字典值位置设 `optional: true` 时路径不存在则省略该键。
- `{"template": "<Jinja 模板>"}`：字符串模板，启用 `StrictUndefined`，支持 `quote`、`to_yaml` 过滤器和 Jinja `default` 兜底；模板语法/变量错误会明确报错。

`task` 节点的 `inputs` 顶层始终按变量名遍历（所以模板变量本身叫 `from` 也不会歧义）；`target_hosts` 支持直接写静态数组，或写 `{"from": "nodes.register.outputs.targets"}` 整体引用上游目标数组。数组元素中的字段也可以分别用绑定对象，例如：

```json
"target_hosts": [
  {
    "resource": "vm",
    "value": {"from": "nodes.register.outputs.ip"},
    "label": "新机"
  }
]
```

### 5.2 上下文键

节点执行前和条件求值时可访问：

```text
inputs.<name>                         流程输入（敏感值仅为 secret:// 引用）
nodes.<node_id>.status                节点状态（含 failed/skipped 等）
nodes.<node_id>.outputs.<name>        上游节点非敏感输出
nodes.<node_id>.task_run_id           当前尝试的子 TaskRun ID（复用节点取来源实例的子任务）
nodes.<node_id>.commit                当前尝试解析到的 commit SHA（如有）
flow_run.id / flow_run.flow_id        流程实例 ID / 流程定义 ID
flow_run.name / flow_run.version      流程名称与版本号
trigger.type                          manual / api / schedule
trigger.triggered_by                  触发人用户 ID
```

### 5.3 条件表达式

复用审批流模块的纯 JSON 条件求值器 `evaluate_condition`（不执行 `eval`）：

```json
{"field": "inputs.env", "op": "eq", "value": "prod"}
{"all": [{"field": "inputs.cpu", "op": "gte", "value": 16}, {"field": "nodes.check.outputs.ok", "op": "eq", "value": true}]}
```

支持 `all`、`any`、`not` 以及 `eq / ne / in / not_in / gt / gte / lt / lte / contains / not_contains / exists / is_empty`。类型不匹配返回 `False`；字段路径按对象 key 逐段查找（列表下标在条件求值器中不作为 dict 路径解析，绑定 `from` 支持列表数字下标）。普通连线的 `edge.data.condition` 可选：非条件节点 `success` 后按条件决定是否走该出线；条件节点出线由 `selected` 目标决定。

---

## 6. 结构化输出契约

统一约定：**可传递给下游的子任务结果放在子 `TaskRun.summary["outputs"]` 字典中**。原 `summary.result`（普通引擎）以及同步/周期任务的原有摘要字段保持不变。

`runner` 只在做 `apply` 时调用引擎的 `collect_outputs`（`plan` 模式返回空 outputs），采集和校验都发生在 `apply` 阶段标记成功之前——输出契约失败会把本次子任务判为 `failed`，下游不会拿到残缺输出。

### 6.1 Ansible 模板

1. `runner` 在子进程环境中注入 `TASK_OUTPUT_FILE=<本任务 workspace>/outputs.json`，并把该文件加入敏感文件清理列表，执行结束/异常收尾时删除。
2. Playbook 将业务结果写入这个环境变量指向的文件：

   ```yaml
   - name: 写出任务流输出
     ansible.builtin.copy:
       dest: "{{ lookup('ansible.builtin.env', 'TASK_OUTPUT_FILE') }}"
       mode: "0600"
       content: "{{ {'private_ip': private_ip, 'instance_id': instance_id} | to_json }}"
   ```

3. 读取规则：文件必须在本任务 workspace 内、大小 ≤ 64 KiB、顶层是 JSON object。未生成文件时：若 `output_schema` 声明了 `required` 输出则节点失败，否则视为 `{}`；文件 JSON 非法时若配置了 `output_schema` 则失败，否则忽略。

### 6.2 Terraform 模板

`apply` 成功后在工作目录执行 `terraform output -json`（60 秒超时、不把原始输出写入日志），读取每个 key 的 `value` 和 `sensitive` 标记后按 `output_schema` 提取。默认 state 锁、`use_lockfile` 等逻辑不变。

### 6.3 `output_schema` 提取与脱敏规则

每个声明项格式：`{"name": "private_ip", "type": "string", "source": "可选原字段路径", "required": false, "sensitive": false}`。

- `type` 可选 `any / string / text / number / bool / object / list`；`source` 默认等于 `name`，支持点路径。
- `output_schema` **非空**：只导出白名单字段；`sensitive=true`、Terraform 原生 `sensitive=true` 或命中已知密钥明文的内容不导出。若是 `required` 输出，遇到敏感值会明确报「包含敏感信息，不能作为明文跨节点传递」，缺失或类型不符会报具体字段名。
- `output_schema` **为空**：自动导出原始结果中非敏感命名的顶层字段（排除 `password/token/secret/...` 命名、Terraform sensitive 标记、包含非引用 `secret://` 或已知密钥明文的值）。
- 精确字符串 `secret://<数字ID>` 被视为密钥引用允许传递（下游敏感变量照常接收引用并解密，不在数据库落明文）；最终整个 `outputs` JSON 不超过 64 KiB。
- 内部模板子任务若 handler 在 `summary` 中写入了 `"outputs"` 字典，流程引擎也会原样作为该节点的 `outputs`；现有 `CMDB/sync` 没有该字段时节点 `outputs` 为 `{}`。

---

## 7. 调度状态机语义

### 7.1 子任务状态对账与边判定

每次 `advance_flow` 先从数据库读取各节点当前尝试（`flow_attempt = node.attempt`）的子 `TaskRun` 同步状态：`queued`→`queued`，`preparing/running`→`running`，终态映射为同名终态，节点 `outputs` 取自 `summary.outputs`。

对 `pending` 节点的每条入边 `u → v`：

| 上游 `u` 状态 / 配置 | 入边结果 |
| --- | --- |
| `pending / waiting / retry_wait / queued / running` | `pending` |
| `skipped` | `inactive` |
| 条件节点 `success` | `outputs.selected == 当前边 target` 时 `matched`，否则 `inactive` |
| `success`（非条件节点） | 连线 `condition` 满足或无条件 → `matched`，否则 `inactive` |
| `failed / timeout` 且节点 `on_failure="continue"` | 按连线 `condition` 得 `matched` 或 `inactive`（条件里可读 `nodes.u.status`） |
| 其他（`stop` 失败或 `canceled`） | `blocked`（整流此时也会设置 `stop_reason`） |

节点推进规则（非终态入边处理顺序：先看整流停机或 `blocked`，再看是否有入边仍 `pending`）：

1. 有 `stop_reason` 或存在 `blocked`：不再派发，`pending` 节点标为 `skipped`（整流取消收尾时未运行节点标 `canceled`）。
2. 仍有入边为 `pending`：继续等待。
3. 入边非空且没有任何 `matched`（全 `inactive`）：节点标 `skipped` 并向后传播跳过。
4. 可进入（无入边或至少一条 `matched`）：
   - `start/end` 立即 `success`；`condition` 选中分支写 `outputs.selected` 后 `success`；`delay` 置 `waiting` 与 `wake_at`，到点后 `success`。
   - `task` 检查当前 `queued/running` 节点数未超过 `max_parallel_nodes` 后渲染参数、校验目标并入队子 `TaskRun`，节点置 `queued`。容量满时本轮保持 `pending`，后续推进再调度。

由此保证：

- 并行分叉后的汇聚节点只执行一次，并等所有有效上游分支完成；
- 条件未选分支为 `skipped`，不会阻塞选中的分支与其他独立并行分支汇聚到下游；
- 因为唯一 `end` 成功时其所有祖先均已终态且所有节点都能到达 `end`，流程正常 `success` 时不会残留另一条还在运行的有效分支。

### 7.2 重试、失败、取消、超时与最终状态

- 子任务 `failed/timeout` 后：若流程尚无 `stop_reason` 且 `node.attempt < retry.max_attempts`，节点进入 `retry_wait`（`wake_at = now + interval_seconds`），不会向外传播完成；到期后创建新 `TaskRun`（`retry_of` 指上一次子任务，`flow_attempt` 递增）。
- 重试耗尽后按节点 `on_failure`：`stop` 写 `flow_run.stop_reason`（timeout 记 `"timeout"`，否则 `"failed"`）；`continue` 保持节点 `failed/timeout` 终态并允许下游边继续匹配。
- 子任务被单独取消（状态 `canceled`）：节点记 `canceled`，并在尚无停机原因时设 `stop_reason="cancel"`，停止后续派发；其他在途兄弟默认自然收尾。任务列表里对任务流子任务的直接「重试」被后端拦截（提示到任务流实例续跑/重跑），避免产生脱离流程树的重试任务；单独「取消」仍允许。
- **取消任务流**：写 `stop_reason="cancel"`，把未派发的 `pending/waiting/retry_wait` 节点标 `canceled`，对所有仍处于 `queued/preparing/running` 的子任务调用 `queue.request_cancel`。**不提前改写运行中节点的状态**：即使外部进程忽略取消最后返回 `success`，节点如实记 `success`，流程因 `stop_reason="cancel"` 最终仍为 `canceled`。
- **超时任务流**：到 `deadline_at` 后设 `stop_reason="timeout"` 并请求取消活动子任务，等子任务真实终态后收口为 `timeout`。
- 只有所有节点实例都进入终态（`success/failed/timeout/canceled/skipped`）才结算 `TaskFlowRun.status`：

| 条件 | 流程终态 |
| --- | --- |
| `stop_reason="cancel"` | `canceled` |
| `stop_reason="timeout"` | `timeout` |
| `stop_reason="failed"` | `failed` |
| 无 `stop_reason`，但存在 `failed/timeout` 节点（来自 `continue` 节点） | `partial_success` |
| 无 `stop_reason`、无失败节点且唯一 `end` 为 `success` | `success`（同时计算流程 `output_schema` 到 `outputs`） |
| 其他异常兜底（如流程输出映射失败） | `failed` 并写明原因 |

### 7.3 断点续跑与重跑（都生成新实例并保留历史）

- **从失败节点续跑** `POST /api/task/flow-runs/{id}/resume/`（body 可选 `{"node_id": "..."}`）：
  - 要求源实例已终态且其所有子 `TaskRun` 已终态。
  - 不指定 `node_id` 时自动取源实例中全部 `failed/timeout/canceled` 节点为起点；指定时该节点必须处于这三种状态之一。
  - 取起点及其所有下游节点并集为待重跑集合 `D`；新实例沿用**源实例原 `flow_version` 和原 `inputs`**、`trigger_type="manual"`、`retry_of=源实例`。
  - 不在 `D` 内且源状态为 `success/skipped` 的节点直接复制状态、输出、解析参数/目标，写 `reused_from`（UI 标记「复用上游」），不创建新子任务；`D` 内节点正常调度执行。不在 `D` 内的节点不可能依赖 `D` 内节点（否则它本身就在 `D` 内），因此复用在拓扑上安全。
- **重跑 / 调整参数** `POST /api/task/flow-runs/{id}/retry/`：body `{inputs?, use_latest_version?}`。`inputs` 不传则沿用源实例输入；`use_latest_version=true` 用流程当前最新发布版本，否则沿用源实例版本；从头执行并关联 `retry_of`。
- 断点续跑不会回滚外部系统已发生的副作用；复用上游输出意味着假定上游创建的外部资源仍然存在。

---

## 8. 并发、Terraform State、重叠策略与幂等

### 8.1 让并行真正并行

- 模板默认并发键仍是 `task-template:<模板ID>:<环境>`（同模板同环境默认串行），但 `TaskTemplate.concurrency_key` 现在支持在 `create_run` 构建上下文后渲染 Jinja 模板（例如 `tfstate:{{ env }}/{{ hostname }}`）；最终解析结果落 `TaskRun.concurrency_key`，`runner` 优先使用它。
- 流程 `task` 节点的 `concurrency_key` 在节点派发前按流程上下文（`inputs`、`nodes` 等）渲染后作为显式覆盖传给 `create_run`；留空时传 `None` 跟随模板规则。
  - 跟随模板：同模板默认仍串行（最安全）；
  - 每次流程独立并行：填写 `flow-node:{{ flow_run.id }}:<节点ID>`（设计器有快捷按钮），使不同实例中的同模板任务并行；
  - 按资源并发：填写与资源/state 对应的模板字符串，让同一目标串行、不同目标并行。
- Terraform `engine_options.state_key` 支持按 `engine_variables(ctx.context)`（不含 `TASK_` 内置变量）渲染，例如 `"vms/{{ env }}/{{ hostname }}.tfstate"`。渲染结果限制字符集 `A-Za-z0-9_./-`、长度 ≤ 240、路径段不能含 `..`，非法时报 `EngineError`。要让同一 state 必串行、不同 state 可并行，建议并发键与 state 维度保持一致（例如 `tfstate:{{ env }}/{{ hostname }}`）。
- 并发键锁在 Worker 内通过现有 PostgreSQL advisory lock 生效；抢不到锁的子任务按现有逻辑延迟 30 秒重排队（节点状态在对账时仍为 `queued`），不会重复执行。

### 8.2 流程实例重叠策略

作用域为同一 `TaskFlow` 下、相同 `overlap_key` 的非终态实例。`overlap_key` 由 `flow.overlap_key` 模板渲染（上下文含 `inputs`、`flow`、`trigger`），空则 `task-flow:{{ flow.id }}`：

- `parallel`：允许并行实例；
- `skip`：存在同组 `queued/running` 实例时拒绝创建并返回 400 明确提示；
- `queue`：存在同组 `running` 实例时新实例以 `status="queued"` 创建（尚无子 `TaskRun`），由 `process_due` 在同组没有 `running` 实例时提升为 `running` 并开始执行；无在途实例时立即启动；
- `cancel_previous`：请求取消同组在途实例，新实例先 `queued`，等被取消的旧实例结束（不再 `running`）后再提升，避免新旧实例同时改资源。被取消的 `queued` 实例不会再被提升，而是直接标记 `canceled`。

### 8.3 幂等键

`POST /api/task/flows/{id}/run/` 支持 body `idempotency_key` 或请求头 `Idempotency-Key`：

- 首次创建后落库（非空全局唯一），记录 `{flow, version_id, inputs}` 哈希；
- 相同 key 相同参数重复请求返回已有 `TaskFlowRun`（不会新建实例或重复派发子任务）；
- 相同 key 不同参数返回 400。

---

## 9. REST API 与权限现状

统一响应 `{code, message, data}`；分页响应 `data: {total, list}`。

**本期权限沿用任务模块现状（未新增权限模型）：**

- 任务流读接口、`POST /api/task/flows/{id}/validate/`、`flow-versions` 读接口、`flow-runs` 读接口：登录即可（`IsAuthenticated`）。
- 任务流草稿写/删除、发布、恢复版本、启动、任务流实例取消/续跑/重跑：`IsAdminUser`。前端按钮显示同样沿用现有任务页的 `roles.includes("admin")`。
- 子 `TaskRun` 可见性、内部任务仅超管执行等规则完全沿用 `queue.create_run` 和 `TaskRunViewSet` 现有行为。

| 方法与路径 | 说明 |
| --- | --- |
| `GET/POST /api/task/flows/` | 列表（`project/enabled/overlap_policy/search` 过滤）/ 创建草稿（`code` 可自动生成默认 `start→end` 图） |
| `GET/PATCH/DELETE /api/task/flows/{id}/` | 详情 / 修改草稿字段与运行策略 / 仅无实例可删 |
| `POST /api/task/flows/{id}/publish/` | 严格校验草稿并发布不可变版本（201 返回版本）；失败 400 且 `data` 含 `{errors, warnings}` 结构化数组 |
| `GET /api/task/flows/{id}/versions/` | 发布版本列表（最多 100 条，含完整 graph/schema 快照） |
| `POST /api/task/flows/{id}/restore_version/` | body `{version_id}`：把指定版本复制回当前草稿（不改变当前发布指针） |
| `POST /api/task/flows/{id}/validate/` | body 可传 `{graph, input_schema, output_schema}` 覆盖预览；200 返回 `{valid, graph, errors, warnings}` |
| `POST /api/task/flows/{id}/run/` | body `{inputs?, version_id?, idempotency_key?}`，202 返回流程实例详情；JWT 调用记 `trigger_type="manual"`，ApiKey 认证记 `"api"` |
| `GET /api/task/flow-versions/`、`GET .../{id}/` | 版本快照列表（`?flow=` 过滤）与详情 |
| `GET /api/task/flow-runs/`、`GET .../{id}/` | 实例列表（`flow/flow_version/status/trigger_type/triggered_by/retry_of` 过滤）与详情（详情含 `graph`、`nodes` 及节点当前子任务/尝试列表） |
| `POST /api/task/flow-runs/{id}/cancel/` | 取消流程实例 |
| `POST /api/task/flow-runs/{id}/resume/` | 断点续跑（`node_id` 可选），202 返回新实例详情 |
| `POST /api/task/flow-runs/{id}/retry/` | 从头重跑/调整参数（`inputs`、`use_latest_version` 可选），202 返回新实例详情 |
| `GET/POST /api/task/schedules/`、`GET/PATCH/DELETE .../{id}/` | 支持 `template` 或 `flow` 二选一；flow 计划校验所选任务流已发布、`input_overrides` 符合发布版本 `input_schema` |
| `POST /api/task/schedules/{id}/run_now/` | 模板计划返回 `TaskRun`；任务流计划立即启动任务流并返回 `TaskFlowRun` 详情（202） |

启动时若图未发布或严格校验不通过，接口直接返回 400 不创建实例；实例启动后某个节点因模板被停用/删除、参数或目标校验失败，则按该节点的自动重试与 `on_failure` 规则在流程实例内记录失败，方便后续续跑。

---

## 10. 前端页面与交互

### 10.1 入口与路由

`frontend/src/router/modules/task/index.ts`：

- `/task/flows`（`name: "TaskFlows"`，标题「任务流」，`menuGroup: "执行"`，位于任务模板之后）；
- `/task/flows/:id/design`（`name: "TaskFlowDesign"`，`showLink: false`）。

菜单权限沿用 `Role.menu_codes`（存前端路由 `name`）：`menu_codes` 含 `"*"` 的角色自动可见；自定义白名单角色如需看到菜单需在角色管理勾选 `TaskFlows`。

访问 `/task/flows?create=1&template=<id>` 可直接打开新建弹窗，创建后进入设计器并把该模板节点预置进开始→结束主干（任务模板列表行内不放置该入口，保持操作列简洁）。

### 10.2 任务流主页与执行详情

- `views/task/flows/index.vue` 两个页签（与 URL `?tab=` 同步）：
  - **任务流定义**（`FlowDefinitionPanel.vue`）：项目/关键词/启停筛选，创建草稿、设计、执行、查看记录、定时计划入口、启停开关、删除保护提示、版本发布状态与节点数展示。
  - **执行记录**（`FlowRunPanel.vue`）：按任务流和状态筛选、5 秒静默轮询、节点进度条、当前活动节点、触发类型、`retry_of` 来源跳转、取消与详情。
- 执行弹窗 `RunFlowDialog.vue`：拉取 `/versions/` 选择已发布版本（默认当前发布版；重跑默认原实例版本），按该版本 `input_schema` 渲染参数控件（含 `secret://` 的 SecretPicker 与必填校验）；重跑时自动剔除接口脱敏的 `"***"` 值提示重填。
- 运行详情 `FlowRunDetailDrawer.vue`：
  - 显示状态（含 `partial_success`、`stop_reason` 收尾提示）、触发、重叠策略、耗时与错误摘要；
  - 只读 Vue Flow 实时拓扑：节点显示实时状态标签与状态色，进行中连线动画；3 秒轮询直到实例终态，关闭抽屉停止；
  - 左侧节点列表 + 下方节点详情：状态、尝试次数、复用标记、错误、非敏感输出、解析参数与目标主机、最近尝试记录，点任意子任务打开现有 `RunDetailDrawer` 查看日志（传 `hideRetry` 隐藏单任务重试/调整按钮）；
  - 管理员可取消任务流、打开「从失败节点续跑」（可选具体失败节点或自动全部失败节点）与「重跑 / 调整参数」，也可直接跳到该任务流的定时计划创建页。

### 10.3 可视化设计器

`views/task/flows/design/index.vue` 三栏布局：

- **左栏**：逻辑控制卡片（条件分支、延迟）与任务模板卡片（按项目/关键词筛选，显示声明的输出名）。支持拖入画布，也支持点击添加：
  - 选中某节点时点击模板会从选中节点连出新节点（适合快速分支/串行）；
  - 点击空白取消选中后添加模板，会自动插入当前主干末端与 `end` 之间。
- **中栏画布**：Vue Flow 自定义节点/连线组件（与详情共用展示样式），防自连/重复边/成环（`hasPath`），不允许删除 `start/end`（提供工具栏「删除所选」），支持自动拓扑分层排列、MiniMap/Controls。连线后条件节点的分支列表自动与出线目标同步（保存时也强制同步一次）。
- **右栏检查器**：
  - 默认显示流程设置（名称、编码、启停、重叠策略/分组键、最大并行数、流程超时、失败取消在途开关）；顶部按钮打开宽弹窗编辑流程输入变量（复用 `VariableSchemaEditor`）与流程最终输出映射（`JsonEditor`）。
  - 选中 `task` 节点：选任务模板（显示引擎，内部模板显示模块/操作选择）、模式与 ref 覆盖、参数绑定编辑器 `BindingValueInput`（固定值可选文本/数字/布尔/JSON 类型、引用上游/流程输入下拉或手输路径、Jinja 文本模板；上游候选只列祖先节点的声明输出，避免误选兄弟节点）、Ansible 目标静态选择或引用上游目标、超时/并发键/重试/失败策略、声明输出预览。
  - 选中 `condition` 节点：展示各出线分支目标、编辑非默认分支 `field/op/value`、设置唯一默认分支。
  - 选中连线：编辑连线说明和附加条件（field/op/value）。
- **顶栏流程操作**：校验（200 返回结构化错误/警告，点击带 `node_id` 的错误直接定位选中节点）、保存草稿、版本历史（预览任意版本图、「复制到草稿」覆盖草稿且不改当前发布指针）、发布（先自动保存草稿再发布，400 时自动弹出后端返回的结构化错误列表）、执行测试（打开运行详情抽屉实时观察）。

### 10.4 模板与定时页配套改动

- **任务模板编辑** `TemplateEditorDrawer.vue`：
  - 新增「结构化输出（供任务流下游引用）」编辑器 `OutputSchemaEditor.vue`（字段名、类型、来源路径、必填、敏感）；
  - 补上模板 `concurrency_key` 输入框（此前保存模板时会把已有并发键重置为空，已修复）；
  - 不支持 `output_schema` 的内部共享模板保持原编辑约束，不会把该字段提交给内部模板更新接口。
- **定时任务页** `views/task/schedules/index.vue`：弹窗新增「目标类型（任务模板 / 任务流）」单选。选择任务流时选择已发布流程（未发布项标注）、编辑 JSON 输入覆盖并展示流程输入变量提示、重叠策略提供并行/跳过/排队/取消上一次；列表「执行目标」列同时展示模板或任务流，任务流「立即执行」返回流程实例 ID。

---

## 11. 验证记录与部署注意事项

### 已完成的验证

1. **后端测试**（PostgreSQL 测试库）：
   - `python manage.py test apps.task` 共 **57 个测试全部通过**（原有 31 个 + 新增 `apps/task/test_flow.py` 26 个）。
   - 覆盖：输出白名单与敏感过滤、Ansible 输出文件读取、Terraform output 解析与 `state_key` 渲染、图成环/可达性/条件分支/非祖先引用校验、类型保留与 optional 绑定、串行输出串联、并行汇聚只跑一次、单实例并行上限、条件跳过与独立并行分支汇聚、自动重试 `retry_of` 链与耗尽策略、`partial_success`、停机等待在途兄弟、取消后子任务迟到 `success` 不覆盖且流程取消、超时、断点续跑复用上游、幂等与重叠策略、CMDB 目标绑定校验、`on_commit` 推进与唯一尝试约束、流程定时计划与 `run_now`、REST 发布/执行/删除保护及重复推进幂等。
   - `python manage.py check`、`python manage.py makemigrations --check --dry-run` 通过。
2. **前端检查与构建**：
   - `pnpm typecheck`（`tsc` + `vue-tsc`）通过；
   - `pnpm build` 生产构建通过。
3. **隔离环境真实进程端到端验证**（用临时 HTTP API 进程、独立 `task_worker` 子进程、真实 `run_schedules --once` 和隔离临时工作池；节点统一使用共享内部 `TaskTemplate`，探针 handler 在临时进程内注册并执行真实定时/子进程循环与数据库收尾，结束后删除全部临时流程、实例、子任务、日志关联、工作池、Worker 节点注册记录、项目、账号与临时文件）：
   - 「创建→注册→并行部署 Agent / DNS→汇聚加监控→健康检查自动重试→条件通知」全流程 `success`；下游确实拿到上游输出 IP（`10.23.45.67`）；两并行分支实测重叠执行约 0.30s 且汇聚在两者完成后才启动；计划内首次失败后由真实 Worker 自动重试第 2 次成功且 `retry_of` 关联正确。
   - 切换 `env=dev` 后默认分支执行、生产分支 `skipped`。
   - 发布 v2 后指定 `version_id=v1` 运行实例仍保持 `version=1` 并成功。
   - 慢任务运行中调用取消接口，子任务真实进入 `canceled`，流程最终 `canceled`，后续节点未执行。
   - `TaskSchedule` 绑定 `flow` 后由真实 `run_schedules --once` 触发产生 `trigger_type="schedule"` 的流程实例并执行成功。
   - 清理校验临时项目、临时工作池、临时用户残留均为 0；临时子进程全部退出。

### 部署与使用注意

- `scheduler` 和 `worker` 在 `ecosystem.config.cjs` 中 `watch: false`。其他环境部署本功能后必须执行迁移并显式重启后端、调度器和 Worker：

  ```bash
  cd backend && .venv/bin/python manage.py migrate
  cd .. && pm2 startOrRestart ecosystem.config.cjs --only free-ops-backend,free-ops-scheduler,free-ops-worker
  ```

  本次本地环境已在确认无运行中/排队任务的前提下重启了 `free-ops-scheduler` 和 `free-ops-worker`，后端由 PM2 watch 自动重载并确认新路由已生效。无需启用 `FREE_OPS_EXTRA_WORKERS`，也不依赖 `workflow_worker`。

- 同一模板默认并发键按模板+环境串行；在画并行分支时，如分支使用了同一模板或需要多个实例同时跑同一模板，请在模板或节点上配置合适的并发键，同时确保 Ansible 目标不冲突、Terraform `state_key` 按资源隔离。
- 修改已发布流程后需要点击「发布」生成新版本，新启动的实例才会按默认策略使用新版本；任务流定义列表的「执行」弹窗也可手动选历史版本。

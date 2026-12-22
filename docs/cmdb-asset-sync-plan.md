# CMDB 资产同步与物理机管理口发现方案

评审稿。目标是从公有云、私有云和机房管理系统持续读取配置，更新已有 CMDB 实例和关系。本文未对真实云账号、机房网络或现场模型做联调。

## 1. 建议怎么做

在 **CMDB → CMDB管理 → 资产同步** 增加一个入口。公有云、OpenStack 和物理机共用数据源管理、字段映射、差异预览、审批、审计。各平台只负责采集和解释自己的数据。第一版单向读入，默认不改源端、不删除 CMDB 资产。

| 用户需要 | 建议路径 | 成功标准 |
| --- | --- | --- |
| 多账号、多地域同步 | 接入四家官方 Python SDK，按账号、地域、资源类型独立执行 | 资源可追溯到源账号，重复执行不产生副本 |
| 给定机房网段找管理 IP | 先查已有台账和主机上报，再接入机房管理平台的授权网段发现结果，用 Redfish 核实归属 | 区分已确认、待核实、冲突和未覆盖，管理 IP 不覆盖业务 IP |
| 接入私有云 | 首先用 openstacksdk 按站点、区域、项目拉取，保留网络与挂载关系 | 同名项目、重叠地址、多个项目可见的共享网络都能正确处理 |

**先做一条完整链路。** 建议先拿一个阿里云账号、一个 OpenStack 项目和一个机房做只读试点。选两个不同云环境可以尽早验证身份、字段和关系设计。机房试点同时确定现有管理平台的覆盖率，避免等四家云接完才发现物理机数据源不足。

## 同步执行方案

**任务平台统一调度和执行，CMDB 维护数据源配置、映射与差异审批。** 参见[工作池与节点](task-workers.md)。

1. **触发**。点击「立即同步」或到达采集时间后，在一个事务中创建任务平台的 TaskRun 和对应的 CMDB SyncRun。所有数据源使用同一内部任务模板，运行时传入模块、操作和数据源 ID。调度器统一扫描 TaskSchedule，同一来源只允许一个批次排队或采集。遇到重叠时默认跳过本轮，也可配置取消上一次。
2. **执行**。任务平台的 `cmdb` 工作池领取任务，调用 CMDB 连接器，在写入差异前再次校验租约、权限和配置版本。采集成功表示比对完成，是否入库由 CMDB 复核状态决定。
3. **复核**。手动、定时采集和重试均自动更新匹配且无冲突的已有资产。新增资源通过「资产发现」确认导入。
4. **运维**。任务列表和同步记录可互相跳转。停用数据源会停止后续采集并取消排队和采集中的批次。暂停工作池只暂停领取，已入队的任务保留，运行中的任务继续执行。

## 2. 用户操作

1. **数据源管理**。在单个数据源配置同步范围，定时采集时生成带数据源参数的计划。定时计划在任务平台维护，卡片「同步」调用同一模板。选择平台、站点或账号、凭证引用和允许的范围。从页面顶部的「字段映射」选择接入平台和资源类型，同平台的所有账号和地域共用这些规则。测试连接显示实际身份、可见区域、服务和权限缺口。更换凭证后重新核对身份。
2. **资产发现**。从启用的机房清单数据源导入文件，或从 NetBox 拉取设备，按序列号核对物理机。各数据源尚未写入 CMDB 的新资源统一在此核对和导入。
3. **同步记录**。按范围查看已拉取、未变化、已写入、待处理和失败数量，显示失败阶段、请求 ID 和最近成功时间。批次内提供只读差异明细，展示来源、外部 ID、旧值、新值、冲突原因和疑似下线。资产详情可跳回对应批次。支持停用数据源和取消未完成批次。

例子：CMDB 里一台服务器已经有业务 IP、机架和负责人。发现新的管理地址后，预览显示该服务器的序列号、管理地址变化和证据来源。确认后仅写管理信息。若同一个地址原先属于另一台服务器，两台的原记录均保留，生成一条冲突供核对。

## 3. 公有云接入

采用产品 SDK 分页获取配置。连接器按能力声明可采集的资源和字段，不能把“没有权限”“平台不支持”和“资源数量为零”混为一谈。

| 平台 | Python SDK 与计算入口 | 范围与实现注意点 |
| --- | --- | --- |
| 阿里云 | `alibabacloud_ecs20140526`，[ECS DescribeInstances](https://help.aliyun.com/zh/ecs/developer-reference/api-ecs-2014-05-26-describeinstances/) | 按账号和地域遍历，跟随 NextToken。大型多账号环境可用[资源中心](https://help.aliyun.com/zh/resource-management/resource-center/product-overview/resource-center-overview)辅助核对覆盖面 |
| 腾讯云 | [按产品安装 SDK](https://cloud.tencent.com/document/sdk)，`tencentcloud-sdk-python-cvm`，[CVM DescribeInstances](https://cloud.tencent.com/document/api/213/15728) | 按账号和地域使用 Offset、Limit，按实例 ID 去重，检查返回总数变化 |
| 华为云 | [Python SDK v3](https://github.com/huaweicloud/huaweicloud-sdk-python-v3)，`huaweicloudsdkecs`，[ECS ListServersDetails](https://support.huaweicloud.com/intl/zh-cn/api-ecs/zh-cn_topic_0094148850.html) | 核对区域、IAM 项目和企业项目可见范围。该接口不含包周期到期时间，未接计费接口时保留旧值 |
| AWS | `boto3`，[EC2 DescribeInstances 分页器](https://docs.aws.amazon.com/boto3/latest/reference/services/ec2/paginator/DescribeInstances.html) | 按分区、账号和 Region，展开 Reservations 下的 Instances。考虑[最终一致性](https://docs.aws.amazon.com/boto3/latest/reference/services/ec2/client/describe_instances.html)，跨账号优先用[角色临时凭证](https://docs.aws.amazon.com/sdkref/latest/guide/feature-assume-role-credentials.html) |

**资源范围与顺序**

- 首批覆盖地域、规格、VPC、子网、安全组、云主机。获取原生 ID、名称、状态、可用区、规格、主辅地址、网络归属、镜像标识、创建时间和允许同步的标签。规格、镜像、网卡和磁盘信息按需查关联服务，同一批次缓存去重。
- 第二批补独立网卡、云盘、弹性 IP 和负载均衡。分别对接阿里云 SLB/ALB/NLB、腾讯云 CLB、华为云 ELB、AWS ELBv2 等产品。先接实例及后端关联，再扩展监听器。不同产品的原生类型随记录保存。
- 后续按需求接数据库、缓存、Kubernetes 等。部分账号只开放计算查询时，先同步可验证的属性，关联标记为待补全。
- 首版建议每日全量对账，可另设高频重点资源刷新。量大时再接各云事件通知，事件只触发指定对象重读，仍保留全量对账。按账号和服务限制并发，限流或临时故障退避重试，拒绝访问直接报告权限缺口。

## 4. 物理机管理口怎么发现

这里的管理口指 BMC 的带外管理地址，例如 iDRAC、iLO、iBMC。需要分别回答“有哪些候选管理地址”和“每个地址管理哪台物理机”。仅凭某个网络服务可访问，无法可靠回答第二个问题。

### 4.1 六种来源与适用条件

| 来源 | 能否找出此前未知的地址 | 优势与局限 |
| --- | --- | --- |
| 硬件管理平台的网段发现 | 可以，在平台支持的设备与授权范围内 | 已部署厂商管理平台时优先。例如 [Dell OpenManage Enterprise 的范围发现任务](https://www.dell.com/support/manuals/en-us/dell-openmanage-enterprise/ome_p_4_0_1_users_guide/create-a-device-discovery-job?guid=guid-fc483a90-5668-4f20-a035-d9a090989fcd)。导入其[设备清单](https://www.dell.com/support/manuals/en-ca/dell-openmanage-enterprise/ome_p_api_guide/get-method-for-device-inventory-details?guid=guid-37f025b1-1042-4a33-a75d-4513e17d1cb8&lang=en-us)，核对管理地址和服务器身份。需验证品牌、型号、版本和许可 |
| 已纳管主机的带内上报 | 可以，不依赖先知道 BMC IP | 利用本机硬件管理接口或厂商工具取得外部管理网配置，同次上报服务器 SN、UUID。适合已装系统的存量机器。关机或无带内支持时受限。参考 [Oracle ILOM 带内管理](https://docs.oracle.com/en/servers/management/ilom/protocol-guide/oracle-ilom-protocol-management-reference-snmp-and-ipmi-firmware-release-5.0-x.pdf) |
| Redfish 标准服务发现 | 可以，取决于设备支持和网络边界 | [DMTF 规范](https://redfish.dmtf.org/schemas/v1/DSP0266_1.14.0.pdf#page=145)将 SSDP 发现定义为可选功能。可接收管理域内已有发现服务的结果，不能假设跨网段可见或全部开启 |
| DHCP、IPAM 和网络管理系统 | 可以提供候选 | [DHCP 租约](https://learn.microsoft.com/en-us/powershell/module/dhcpserver/get-dhcpserverv4lease)可给出地址和客户端标识，结合管理 VLAN、交换机已有 MAC 表、布线记录交叉核对。静态配置可能无租约，MAC 厂商前缀和交换机端口都不能单独证明身份 |
| DCIM 或裸金属管理系统 | 可以找回已登记但 CMDB 未录入的地址 | [NetBox](https://netbox.readthedocs.io/en/stable/models/dcim/device/)有序列号和带外 IP 字段。[OpenStack Ironic](https://docs.openstack.org/ironic/2026.2/admin/drivers/redfish.html)可能已登记管理端点，仅接收经授权导出的非敏感字段。记录可能过期 |
| 已知端点的认证只读核验 | 可补充其他接口地址，起点需已知 | 根据 [Redfish 资源模型](https://redfish.dmtf.org/schemas/v1/DSP0268_2025.2.pdf)核对管理控制器、受管系统、SN、UUID、管理网卡和地址。旧设备可采信现有 IPMI 或 SNMP 管理系统的认证清单。需处理厂商差异及一控多机 |

### 4.2 推荐工作流程

1. 将机房、管理网络域（VRF 或 VLAN）、授权 CIDR、排除段和采集来源绑定。相同私网地址可能属于不同机房。网段用于限定盘点范围，页面明确区分“只核对台账”和“已接入范围发现”。
2. 优先合并台账、带内上报和厂商平台清单。需要发现未知静态 IP 时，使用机房已授权的范围发现任务，CMDB 关联任务 ID、覆盖范围和结果。隔离机房通过本地采集服务向中心单向提交过滤后的记录，不开放中心到全部管理网的直连。
3. 对可验证的端点，按管理控制器与受管系统的关联确认身份。排除主机业务网卡、本地 USB 虚拟网卡和仅主机可见的[Redfish Host Interface](https://www.dmtf.org/sites/default/files/standards/documents/DSP0270_1.0.pdf)地址。共享网口允许业务 IP 和 BMC IP 同时存在。
4. 证据分级。认证清单或可信主机上报能给出管理地址和唯一匹配的有效厂商＋SN，且 UUID 无冲突，才可建议关联。首次关联须确认。仅有租约、主机名、MAC 或服务公告时保留候选。占位 SN、多个匹配、更换主板、地址复用、共享机箱均转人工核实。
5. 报告区分已确认、待核实、冲突、已登记但本次未见、范围未覆盖。以机房已知物理机清单为分母计算覆盖率，未知分母只报数量。失联不等于退役。

**现场选择**：已有统一管理平台，先对接其网段任务和库存。混合品牌且已有操作系统管理能力，先做带内上报与 Redfish 核对。只有一个网段、没有管理平台和上报能力时，可以先导入网络侧候选，但对静态地址、未发布发现信息的设备无法承诺全量识别。此时需补机房侧发现能力或上架登记流程，单靠 CMDB 里的 CIDR 过滤无法发现这些机器。

**存储建议**：首版在物理机详情单独展示管理地址、MAC、控制器类型、来源和最后确认时间。建议建立管理端点记录，保存站点、网络域、地址、控制器标识、受管系统标识、证据与核验时间，允许一个系统多个端点、一个控制器管理多个系统。仅在有唯一首选地址时投影到可选的 `bmc_ip` 字段。绝不写入物理机业务 `ip`、云主机 `ssh_addr` 或 SSH 凭证。

## 5. 私有云接入

首选 `openstacksdk`。每个 OpenStack 部署分配稳定的站点标识，登记 Keystone 地址、Region、接口类型、CA 信任链和项目范围。优先用[项目级应用凭证](https://docs.openstack.org/keystone/latest/user/application_credentials.html)授予最小可用读取权限。测试时列出服务目录并逐项验证读取能力，多项目按授权分别接入。

| 服务 | 采集对象 | 映射要点 |
| --- | --- | --- |
| [Nova](https://docs.openstack.org/openstacksdk/latest/user/guides/compute.html) | 实例、规格、可用区、状态 | 建议用 `cloud_vm` 表示租户云主机，保留站点和项目 ID。已在 `vm` 建档的先认领，避免同机重复建档 |
| [Neutron](https://docs.openstack.org/openstacksdk/latest/user/guides/network.html) | 网络、子网、端口、浮动 IP、安全组 | 通过[端口的设备、子网和安全组信息](https://docs.openstack.org/openstacksdk/2026.1/user/resources/network/v2/port.html)恢复关联，过滤非计算端口。保留多网卡和多 IP，浮动 IP 通过端口绑定。普通二层网络优先映射独立网络模型，只有业务语义相符才映射 VPC |
| [Cinder](https://docs.openstack.org/openstacksdk/latest/user/guides/block_storage.html) / Glance | 卷、挂载、镜像 | 按卷和实例 ID 关联。卷启动时镜像信息可能缺失，保留“未知”，不猜测系统版本 |
| Octavia / Ironic | 负载均衡、裸金属节点 | 有服务且获授权时才启用。裸金属节点只做身份和管理地址核对，不能把 Nova 实例直接认作物理机 |

**共享资源示例**：项目 A、B 都能看到同一个 Neutron 网络。以站点、区域、资源类型和网络 UUID 识别同一资产，单独记录 A、B 各自的可见性。B 不再可见时只调整 B 的观察记录。保留云项目 ID 与 CMDB 业务项目的独立映射，不按同名自动归属。

后续可增加 VMware vCenter 连接器。其[虚拟机列表接口](https://developer.broadcom.com/xapis/vsphere-automation-api/latest/api/vcenter/vm/get/)有规模上限，大环境按数据中心或集群分区核对完整性。其他私有云按实际部署选择官方 SDK 或只读 API，复用相同的身份、映射和审计流程。

## 6. 怎么接到 free-ops

### 6.1 现有能力与改动

| 现有代码 | 建议改动 |
| --- | --- |
| [CMDB 模型](../backend/apps/cmdb/models.py)、[样例数据](../backend/apps/cmdb/management/commands/seed_cmdb_data.py) | 复用 AssetModel、ModelField、AssetInstance、InstanceValue 和 InstanceRelation。样例中的 `region`、`flavor`、`vpc`、`subnet`、`security_group`、`cloud_vm`、`slb`、`physical_machine` 作为映射模板，启动前检查现场字段、枚举和唯一约束 |
| [校验与写入](../backend/apps/cmdb/serializers.py)、[关系处理](../backend/apps/cmdb/views.py)、[权限服务](../backend/apps/cmdb/services/permissions.py) | 复用 validate_instance_data、write_instance_values、record_change。把关系绑定、方向和基数校验抽为共享服务。新增和更新分别检查模型、字段权限，预览与日志按订阅和可读字段过滤 |
| [凭证类型](../backend/apps/secret/constants.py)、[凭证服务](../backend/apps/secret/services.py) | 复用 access_key 和 SecretAccessLog。补 OpenStack 应用凭证、角色配置及按需获取短期凭证的能力。任务只存凭证引用，使用时记录数据源与批次，凭证使用权单独授权 |
| [任务队列](../backend/apps/task/services/queue.py)、[定时解析](../backend/apps/task/services/cron.py)、[部署配置](../ecosystem.config.cjs) | 使用任务平台的调度器和 TaskRun 队列。内部任务按注册的模块和操作分发，CMDB 资产同步按数据源参数进入 cmdb 工作池，无需代码仓库 |
| [主机清单](../backend/apps/task/services/inventory.py)、[CMDB 管理菜单](../frontend/src/router/modules/cmdb/manage.ts) | `physical_machine.ip` 仍用于任务连接。“资产同步”菜单下提供四个入口，资产数据导航保持原有折叠逻辑 |

### 6.2 最小数据结构与接口

| 拟新增对象 | 保存内容 |
| --- | --- |
| SyncSource | 平台、站点标识、验证过的账号、凭证引用、授权范围，以及同步的资源类别、周期、执行身份、策略 |
| SyncPlatformMapping | 按接入平台保存各类资源的目标模型、匹配标识及字段映射 |
| SyncRun / SyncScope | 批次、触发者、配置快照、租约，及每个账号或项目、地域、资源类型的执行状态、页数、计数和完整性 |
| ExternalResource / ResourceObservation | 稳定的外部身份到 CMDB 实例的绑定，来源范围、最后发现时间、最后成功同步值和连续缺失次数。配置删除或轮换凭证不改变资产身份 |
| SyncDiff / ManagedRelation | 待审差异、依据、解决方式和关联的 InstanceChange，另记哪些关系由哪条同步规则创建。手工关系不可自动接管 |
| ManagementEndpoint / EndpointBinding | 管理地址、网络域、控制器身份、核验证据、关联的物理机与受管系统标识。候选可以暂不关联资产 |

建议在 `/api/cmdb/sync/` 下提供数据源配置、连接测试、预览、批次确认、取消、按失败范围重试、候选认领和运行记录接口。长任务返回批次 ID。页面按批次刷新进度，确认操作带预览版本并保证重复提交只应用一次。

### 6.3 同步与冲突处理

1. **预检**。连接器返回身份、服务能力、可读范围。比对目标模型必填项、引用、枚举和唯一约束。缺失字段给出修复清单。若现场将 `instance_id` 设成全模型唯一而跨账号存在冲突，阻止写入并提示调整唯一规则，不擅自修改既有模型。
2. **采集**。连接器输出原生身份、标准属性、来源时间、引用和关系。只暂存允许的字段，不保存整个 SDK 响应。每个范围单独判断分页是否完成，记录失败原因。远端请求不占用数据库事务。
3. **识别**。公有云按平台及分区、资源所属账号、原生作用域、资源类型、原生 ID 建唯一约束。区域资源含地域，全局资源用固定全局作用域。私有云按部署站点和资源原生唯一性确定作用域。凭证、计划 ID、名称和 IP 都不作为资产身份。无绑定时优先检查旧资产，身份不足或多条匹配进入认领队列。不同来源指向同一资产需明确批准。
4. **计算差异**。云端负责规格、状态、网络等已映射属性。负责人、业务项目、机架、采购、备注和登录配置默认人工维护。比较上次同步值、当前 CMDB 值、本次来源值，双方均改且不一致时提交冲突。未返回字段保留原值，只有明确为空且规则允许才清空。统一内存单位、时间和状态枚举，未知状态保留源值待映射。
5. **预览与写入**。预览不写资产。确认时复查权限、源身份、映射版本、目标实例版本与差异是否过期。先解析基础资源，再写依赖实例，最后补关系。引用字段写 CMDB 实例 ID。必填引用未解析则暂缓该条，可选引用缺失保留原值。多网卡、多安全组优先写关系，缺少模型绑定时提示补齐。按实例短事务写入绑定、字段和变更记录，无变化只更新时间戳，不生成变更历史。
6. **缺失保护**。建议同一责任范围连续 3 次完整全量未见且跨越至少 24 小时才标记“疑似下线”，仅供复核。增量、预览、取消、权限变化、范围缩小、分页中断、异常空结果和大幅下降都不累计。多来源仍有可信记录时不标下线。重新发现即恢复。默认不自动删除实例和手工关系。
7. **恢复**。同一责任范围同一时间仅允许一个写入批次。租约失效后旧进程不可继续提交。失败范围可重跑。错误映射先停用对应数据源，再按批次生成反向差异，只回退仍等于该批次写入值的字段。新增资产和已被后续修改的记录转人工复核。

**部署与权限**：第一版可由中心 Worker 读取可达的云 API。隔离机房使用站点级采集服务，绑定站点身份、白名单和有效期，中心复核来源范围。校验服务证书和私有 CA，自定义端点及服务目录仅允许 HTTPS，禁止 URL 内嵌凭证。定时任务使用受限执行身份，停用或撤权后停止运行。映射只允许选字段和预设转换，凭证、用户数据、密钥、未经筛选的标签和厂商驱动参数不进差异或日志。管理地址属于敏感运维信息，单独限制查看与导出。

## 7. 交付顺序与验收

| 阶段 | 工作 | 验收条件 |
| --- | --- | --- |
| 试点 | 取现场模型定义、脱敏样本、只读测试范围，盘点机房品牌和可用数据源 | 输出字段缺口、可见范围、管理口覆盖和冲突清单，预览对资产零写入 |
| 首个可用版本 | 公共同步流程，阿里云和 OpenStack 的主机与网络，接入一种现场可用的管理口来源和身份确认 | 同一清单运行两次，第二次零新增、零重复关系。人工维护字段和物理机业务 IP 保持不变 |
| 补齐平台 | 腾讯云、华为云、AWS，补接机房范围发现结果、带内上报和 Redfish 核验，开放受控定时更新 | 四云逐一与授权清单按原生 ID 对账。机房静态地址、动态地址、共享网口、重复 SN 和地址复用均有测试 |
| 扩展 | 卷、弹性 IP、负载均衡、事件刷新及其他私有云 | 单地域失败不影响其他区域，部分清单不触发下线，批次可追溯和纠错 |

上线前还应覆盖三类回归。第一，轮换凭证、手动和定时同时触发、分页重复和 Worker 中断不会重复建档。第二，OpenStack 共享网络、同名项目和跨机房重叠 IP 均隔离正确。第三，撤权后无法继续写入，日志查不到密钥，确认前被人工编辑的字段不会被静默覆盖。

**试点待核实**：实际各账号资源量与刷新时效、现有模型唯一约束、OpenStack 版本与可见服务、物理机厂商与代际、是否已有统一管理平台、管理网络隔离方式、静态地址比例和带内管理覆盖。用这些信息确定首个机房连接器和容量，再估工期。

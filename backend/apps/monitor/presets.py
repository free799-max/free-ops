"""内置指标查询与告警规则模板。

页面依赖的字段：
- overview 用 SCOPE_CHARTS：按分类列出应当展示的趋势图，没有数据的图由前端隐藏；
- 资源详情用 KIND_CHARTS：按 kind 给出该类型实例的关键指标；
- 新建规则时用 RULE_TEMPLATES：一键带出常用的标准表达式。

表达式里的 ``{{match}}`` 是标签占位符：资源详情页会替换成
``,instance="10.0.0.5:9100"``，概览页替换成空串。所以同一个表达式既
能查全局趋势，也能查单个实例，不需要维护两份。

所有表达式都按导出器社区约定编写（node_exporter / mysqld_exporter /
redis_exporter / nginx-prometheus-exporter / kafka_exporter / blackbox_exporter）。
"""

SCOPE_LABELS = {
    "infra": "基础监控",
    "middleware": "中间件监控",
    "log": "日志监控",
    "application": "应用监控",
}

SCOPE_KINDS = {
    "infra": ["host"],
    "middleware": ["mysql", "postgresql", "redis", "mongodb", "nginx",
                   "kafka", "rabbitmq", "elasticsearch", "kubernetes"],
    "log": ["log_source"],
    "application": ["app"],
}

KIND_LABELS = {
    "host": "主机",
    "mysql": "MySQL",
    "postgresql": "PostgreSQL",
    "redis": "Redis",
    "mongodb": "MongoDB",
    "nginx": "Nginx",
    "kafka": "Kafka",
    "rabbitmq": "RabbitMQ",
    "elasticsearch": "Elasticsearch",
    "kubernetes": "Kubernetes",
    "app": "应用",
    "log_source": "日志源",
}

SEVERITY_LABELS = {"critical": "严重", "warning": "警告", "info": "提示"}

PALETTE = ["#2080f0", "#18a058", "#f0a020", "#d03050", "#8b5cf6", "#14b8a6"]

NODE_FS_FILTER = 'fstype!~"tmpfs|overlay|squashfs|nsfs|proc|sysfs"'
NODE_NET_FILTER = 'device!~"lo|veth.*|docker.*|br-.*|cni.*"'


def _chart(key, title, expr, unit="", kind="line", description=""):
    return {
        "key": key, "title": title, "expr": expr, "unit": unit,
        "kind": kind, "description": description,
    }


M = "{{match}}"
FS_MATCH = "{" + NODE_FS_FILTER + M + "}"
NET_MATCH = "{" + NODE_NET_FILTER + M + "}"


INFRA_CHARTS = [
    _chart("cpu", "CPU 使用率",
           '100 - avg(rate(node_cpu_seconds_total{mode="idle"{{match}}}[5m])) * 100',
           "%"),
    _chart("memory", "内存使用率",
           "(1 - sum(node_memory_MemAvailable_bytes{{match}}) "
           "/ sum(node_memory_MemTotal_bytes{{match}})) * 100", "%"),
    _chart("disk", "磁盘使用率（最高）",
           "max((1 - node_filesystem_avail_bytes" + FS_MATCH +
           " / node_filesystem_size_bytes" + FS_MATCH + ") * 100)",
           "%"),
    _chart("load", "系统负载（1 分钟）",
           "avg(node_load1{{match}})", ""),
    _chart("net", "网络流量",
           "sum(rate(node_network_receive_bytes_total" + NET_MATCH +
           "[5m]))", "B/s",
           description="所有网卡入向速率"),
]

MIDDLEWARE_CHARTS = [
    _chart("mysql_conn", "MySQL 连接数",
           "sum(mysql_global_status_threads_connected{{match}})", "个"),
    _chart("mysql_qps", "MySQL QPS",
           "sum(rate(mysql_global_status_queries{{match}}[5m]))", "次/s"),
    _chart("redis_clients", "Redis 客户端连接",
           "sum(redis_connected_clients{{match}})", "个"),
    _chart("redis_mem", "Redis 内存占用",
           "sum(redis_memory_used_bytes{{match}}) / 1024 / 1024", "MB"),
    _chart("nginx_active", "Nginx 活跃连接",
           "sum(nginx_connections_active{{match}})", "个"),
    _chart("nginx_5xx", "Nginx 5xx 比例",
           'sum(rate(nginx_http_requests_total{status=~"5.."{{match}}}[5m])) '
           "/ sum(rate(nginx_http_requests_total{{match}}[5m])) * 100", "%"),
    _chart("kafka_lag", "Kafka 消费积压",
           "sum(kafka_consumergroup_lag{{match}})", "条"),
    _chart("rabbit_ready", "RabbitMQ 待消费消息",
           "sum(rabbitmq_queue_messages_ready{{match}})", "条"),
    _chart("es_heap", "Elasticsearch 堆内存使用率",
           'sum(elasticsearch_jvm_memory_used_bytes{area="heap"{{match}}}) '
           '/ sum(elasticsearch_jvm_memory_max_bytes{area="heap"{{match}}}) * 100',
           "%"),
    _chart("pg_conn", "PostgreSQL 连接数",
           "sum(pg_stat_activity_count{{match}})", "个"),
    _chart("mongo_conn", "MongoDB 连接数",
           'sum(mongodb_connections{state="current"{{match}}})', "个"),
    _chart("k8s_pods", "Kubernetes 运行中 Pod",
           'sum(kube_pod_status_phase{phase="Running"{{match}}})', "个"),
]

APP_CHARTS = [
    _chart("app_qps", "请求量（QPS）",
           "sum(rate(http_requests_total{{match}}[5m]))", "次/s"),
    _chart("app_errors", "5xx 错误率",
           'sum(rate(http_requests_total{status=~"5.."{{match}}}[5m])) '
           "/ sum(rate(http_requests_total{{match}}[5m])) * 100", "%"),
    _chart("app_p99", "P99 延迟",
           "histogram_quantile(0.99, "
           "sum by (le)(rate(http_request_duration_seconds_bucket{{match}}[5m])))",
           "s"),
    _chart("app_probe", "探活成功率（blackbox）",
           "avg(probe_success{{match}}) * 100", "%"),
]

SCOPE_CHARTS = {
    "infra": INFRA_CHARTS,
    "middleware": MIDDLEWARE_CHARTS,
    "application": APP_CHARTS,
    "log": [],
}

KIND_CHARTS = {
    "host": [
        _chart("cpu", "CPU 使用率",
               '100 - avg by (instance) '
               '(rate(node_cpu_seconds_total{mode="idle"{{match}}}[5m])) * 100',
               "%"),
        _chart("memory", "内存使用率",
               "(1 - node_memory_MemAvailable_bytes{{match}} "
               "/ node_memory_MemTotal_bytes{{match}}) * 100", "%"),
        _chart("disk", "根分区使用率",
               '(1 - node_filesystem_avail_bytes{mountpoint="/"{{match}}} '
               '/ node_filesystem_size_bytes{mountpoint="/"{{match}}}) * 100',
               "%"),
        _chart("net", "网络入向速率",
               "sum by (instance)(rate(node_network_receive_bytes_total" +
               NET_MATCH + "[5m]))", "B/s"),
    ],
    "mysql": [
        _chart("conn", "连接数",
               "mysql_global_status_threads_connected{{match}}", "个"),
        _chart("qps", "QPS",
               "rate(mysql_global_status_queries{{match}}[5m])", "次/s"),
        _chart("slow", "慢查询",
               "rate(mysql_global_status_slow_queries{{match}}[5m])", "次/s"),
        _chart("buffer", "Buffer Pool 使用",
               "mysql_global_status_innodb_buffer_pool_bytes_data{{match}} "
               "/ 1024 / 1024", "MB"),
    ],
    "postgresql": [
        _chart("conn", "连接数", "pg_stat_activity_count{{match}}", "个"),
        _chart("tps", "事务提交",
               "rate(pg_stat_database_xact_commit{{match}}[5m])", "次/s"),
        _chart("locks", "锁数量", "pg_locks_count{{match}}", "个"),
    ],
    "redis": [
        _chart("clients", "客户端连接",
               "redis_connected_clients{{match}}", "个"),
        _chart("qps", "命令处理",
               "rate(redis_commands_processed_total{{match}}[5m])", "次/s"),
        _chart("mem", "内存占用",
               "redis_memory_used_bytes{{match}} / 1024 / 1024", "MB"),
        _chart("hit", "命中率",
               "rate(redis_keyspace_hits_total{{match}}[5m]) "
               "/ (rate(redis_keyspace_hits_total{{match}}[5m]) "
               "+ rate(redis_keyspace_misses_total{{match}}[5m])) * 100", "%"),
    ],
    "mongodb": [
        _chart("conn", "连接数",
               'mongodb_connections{state="current"{{match}}}', "个"),
        _chart("ops", "操作速率",
               "rate(mongodb_op_counters_total{{match}}[5m])", "次/s"),
        _chart("mem", "常驻内存",
               'mongodb_memory{type="resident"{{match}}} / 1024 / 1024', "MB"),
    ],
    "nginx": [
        _chart("active", "活跃连接", "nginx_connections_active{{match}}", "个"),
        _chart("requests", "请求速率",
               "rate(nginx_http_requests_total{{match}}[5m])", "次/s"),
        _chart("5xx", "5xx 比例",
               'rate(nginx_http_requests_total{status=~"5.."{{match}}}[5m]) '
               "/ rate(nginx_http_requests_total{{match}}[5m]) * 100", "%"),
    ],
    "kafka": [
        _chart("lag", "消费积压", "kafka_consumergroup_lag{{match}}", "条"),
        _chart("partitions", "分区数", "kafka_topic_partitions{{match}}", "个"),
        _chart("produce", "消息写入速率",
               "rate(kafka_server_brokertopicmetrics_messagesin_total"
               "{{match}}[5m])", "条/s"),
    ],
    "rabbitmq": [
        _chart("ready", "待消费消息",
               "rabbitmq_queue_messages_ready{{match}}", "条"),
        _chart("consumers", "消费者",
               "rabbitmq_queue_consumers{{match}}", "个"),
        _chart("publish", "投递速率",
               "rate(rabbitmq_queue_messages_published_total{{match}}[5m])",
               "条/s"),
    ],
    "elasticsearch": [
        _chart("status", "集群状态",
               "elasticsearch_cluster_health_status{{match}}", ""),
        _chart("docs", "文档数", "elasticsearch_indices_docs{{match}}", "个"),
        _chart("search", "查询速率",
               "rate(elasticsearch_indices_search_query_total{{match}}[5m])",
               "次/s"),
        _chart("heap", "堆内存使用率",
               'elasticsearch_jvm_memory_used_bytes{area="heap"{{match}}} '
               '/ elasticsearch_jvm_memory_max_bytes{area="heap"{{match}}} * 100',
               "%"),
    ],
    "kubernetes": [
        _chart("nodes", "Ready 节点",
               'sum(kube_node_status_condition{condition="Ready",status="true"'
               "{{match}}})", "个"),
        _chart("pods", "运行中 Pod",
               'sum(kube_pod_status_phase{phase="Running"{{match}}})', "个"),
        _chart("restarts", "容器重启",
               "sum(rate(kube_pod_container_status_restarts_total"
               "{{match}}[15m]))", "次/s"),
    ],
    "app": [
        _chart("qps", "QPS", "sum(rate(http_requests_total{{match}}[5m]))",
               "次/s"),
        _chart("errors", "5xx 错误率",
               'sum(rate(http_requests_total{status=~"5.."{{match}}}[5m])) '
               "/ sum(rate(http_requests_total{{match}}[5m])) * 100", "%"),
        _chart("p99", "P99 延迟",
               "histogram_quantile(0.99, "
               "sum by (le)(rate(http_request_duration_seconds_bucket"
               "{{match}}[5m])))", "s"),
        _chart("probe", "探活成功率", "probe_success{{match}} * 100", "%"),
    ],
}


def _template(name, scope, expr, *, operator="gt", threshold=0,
              for_seconds=0, severity="warning", kind="metric",
              summary="", description=""):
    return {
        "name": name, "scope": scope, "kind": kind, "expr": expr,
        "operator": operator, "threshold": threshold,
        "for_seconds": for_seconds, "severity": severity,
        "summary": summary or name, "description": description,
    }


RULE_TEMPLATES = [
    _template(
        "主机失联", "infra", "1 - up{{match}}",
        threshold=0, for_seconds=60, severity="critical",
        description="目标实例的 node_exporter 不可达"),
    _template(
        "CPU 使用率过高", "infra",
        '100 - avg by (instance) '
        '(rate(node_cpu_seconds_total{mode="idle"{{match}}}[5m])) * 100',
        threshold=85, for_seconds=300),
    _template(
        "内存使用率过高", "infra",
        "(1 - node_memory_MemAvailable_bytes{{match}} "
        "/ node_memory_MemTotal_bytes{{match}}) * 100",
        threshold=90, for_seconds=300),
    _template(
        "磁盘可用空间不足", "infra",
        "(1 - node_filesystem_avail_bytes" + FS_MATCH +
        " / node_filesystem_size_bytes" + FS_MATCH + ") * 100",
        threshold=85, for_seconds=300),
    _template(
        "MySQL 连接数过高", "middleware",
        "mysql_global_status_threads_connected{{match}}",
        threshold=400, for_seconds=300),
    _template(
        "Redis 内存使用率过高", "middleware",
        "redis_memory_used_bytes{{match}} / redis_memory_max_bytes{{match}} * 100",
        threshold=90, for_seconds=300),
    _template(
        "Nginx 5xx 比例过高", "middleware",
        'sum(rate(nginx_http_requests_total{status=~"5.."{{match}}}[5m])) '
        "/ sum(rate(nginx_http_requests_total{{match}}[5m])) * 100",
        threshold=5, for_seconds=300),
    _template(
        "应用 5xx 错误率过高", "application",
        'sum(rate(http_requests_total{status=~"5.."{{match}}}[5m])) '
        "/ sum(rate(http_requests_total{{match}}[5m])) * 100",
        threshold=5, for_seconds=300, severity="critical"),
    _template(
        "应用 P99 延迟过高", "application",
        "histogram_quantile(0.99, "
        "sum by (le)(rate(http_request_duration_seconds_bucket"
        "{{match}}[5m])))",
        threshold=1, for_seconds=300),
    _template(
        "应用探活失败", "application", "1 - probe_success{{match}}",
        threshold=0, for_seconds=60, severity="critical"),
    _template(
        "错误日志突增", "log",
        'sum(count_over_time({app=~".+"} |= "ERROR" [5m]))',
        kind="log", threshold=50, for_seconds=0, severity="warning",
        description="5 分钟内 ERROR 日志条数超过阈值"),
]

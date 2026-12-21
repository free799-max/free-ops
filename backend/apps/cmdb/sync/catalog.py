"""连接器只输出这里声明的字段，映射配置不执行用户代码。"""
import ipaddress
import re
from urllib.parse import urlsplit

from rest_framework.exceptions import ValidationError

KEYS = {"vpc": "vpc_id", "subnet": "subnet_id", "security_group": "sg_id",
        "cloud_vm": "instance_id", "physical_machine": "sn"}
FIELDS = {
    "vpc": "vpc_id name provider region status is_default cidr ipv6_cidr subnet_count route_table_count description",
    "subnet": "subnet_id name vpc zone status cidr ipv6_cidr gateway available_ip_count description",
    "security_group": ("sg_id name provider region vpc type rule_count inbound_rule_count "
                       "outbound_rule_count instance_count description"),
    "cloud_vm": ("instance_id name provider region zone status os image flavor cpu memory_gb "
                 "system_disk_gb data_disk_gb private_ip public_ip vpc subnet security_group"),
    "physical_machine": "sn bmc_ip bmc_mac bmc_type bmc_firmware hardware_uuid manufacturer model_no",
}
FIELDS = {kind: fields.split() for kind, fields in FIELDS.items()}
PROTECTED = {"project", "owner", "remark", "ip", "hostname", "rack", "idc", "ssh_addr",
             "ssh_user", "ssh_auth_type", "ssh_port", "api_server", "api_token", "kubeconfig"}

FIELD_LABELS = {
    "instance_id": "实例 ID", "name": "名称", "provider": "云厂商", "region": "地域",
    "zone": "可用区", "status": "状态", "os": "操作系统", "image": "镜像 ID", "flavor": "实例规格",
    "cpu": "CPU 核数", "memory_gb": "内存（GB）", "system_disk_gb": "系统盘（GB）", "data_disk_gb": "数据盘（GB）",
    "private_ip": "内网 IP", "public_ip": "公网 IP", "vpc": "所属 VPC",
    "subnet": "子网 / 交换机", "security_group": "安全组", "vpc_id": "VPC ID",
    "cidr": "网段 CIDR", "ipv6_cidr": "IPv6 网段", "is_default": "默认 VPC",
    "subnet_count": "子网数", "route_table_count": "路由表数", "description": "描述",
    "subnet_id": "子网 ID", "gateway": "网关地址", "available_ip_count": "可用 IP 数",
    "sg_id": "安全组 ID", "type": "安全组类型", "rule_count": "规则总数",
    "inbound_rule_count": "入方向规则数", "outbound_rule_count": "出方向规则数",
    "instance_count": "绑定实例数", "sn": "序列号", "bmc_ip": "带外管理 IP",
    "bmc_mac": "带外管理 MAC", "bmc_type": "管理控制器类型", "bmc_firmware": "管理控制器固件版本",
    "hardware_uuid": "硬件 UUID", "manufacturer": "厂商", "model_no": "型号",
}

# 只允许补建类型确定的可选属性，模型标识、枚举和引用由管理员在模型管理中定义。
OPTIONAL_FIELDS = {
    "cloud_vm": {"cpu": "int", "memory_gb": "float", "system_disk_gb": "int",
                 "data_disk_gb": "int", "zone": "char", "os": "char", "image": "char",
                 "private_ip": "char", "public_ip": "char"},
    "vpc": {"is_default": "bool", "cidr": "char", "ipv6_cidr": "char",
            "subnet_count": "int", "route_table_count": "int", "description": "text"},
    "subnet": {"zone": "char", "cidr": "char", "ipv6_cidr": "char", "gateway": "char",
               "available_ip_count": "int", "description": "text"},
    "security_group": {"rule_count": "int", "inbound_rule_count": "int",
                       "outbound_rule_count": "int", "instance_count": "int", "description": "text"},
    "physical_machine": {code: "char" for code in FIELDS["physical_machine"] if code != "sn"},
}

# 只声明平台接口实际提供的属性，provider 和 region 由标准化补充。
PROVIDER_FIELDS = {
    "aliyun": {
        "cloud_vm": "instance_id name zone status os image flavor cpu memory_gb private_ip public_ip vpc subnet security_group",
        "vpc": "vpc_id name cidr ipv6_cidr is_default status subnet_count route_table_count description",
        "subnet": "subnet_id name vpc zone cidr ipv6_cidr status available_ip_count description",
        "security_group": "sg_id name vpc type rule_count instance_count description",
    },
    "tencent": {
        "cloud_vm": ("instance_id name zone status os image flavor cpu memory_gb system_disk_gb "
                     "data_disk_gb private_ip public_ip vpc subnet security_group"),
        "vpc": "vpc_id name cidr ipv6_cidr is_default",
        "subnet": "subnet_id name vpc zone cidr ipv6_cidr available_ip_count",
        "security_group": "sg_id name description",
    },
    "huawei": {
        "cloud_vm": "instance_id name zone status image flavor cpu memory_gb private_ip public_ip vpc security_group",
        "vpc": "vpc_id name cidr status description",
        "subnet": "subnet_id name vpc zone cidr ipv6_cidr gateway status available_ip_count description",
        "security_group": "sg_id name vpc rule_count inbound_rule_count outbound_rule_count description",
    },
    "aws": {
        "cloud_vm": "instance_id name zone status image flavor private_ip public_ip vpc subnet security_group",
        "vpc": "vpc_id name cidr status is_default",
        "subnet": "subnet_id name vpc zone cidr status available_ip_count",
        "security_group": "sg_id name vpc description",
    },
    "openstack": {
        "cloud_vm": "instance_id name zone status image flavor cpu memory_gb private_ip public_ip vpc subnet security_group",
        "vpc": "vpc_id name status subnet_count description",
        "subnet": "subnet_id name vpc cidr gateway description",
        "security_group": "sg_id name rule_count inbound_rule_count outbound_rule_count description",
    },
    "inventory": {"physical_machine": " ".join(FIELDS["physical_machine"])},
    "netbox": {"physical_machine": "sn bmc_ip manufacturer model_no"},
}


def fields_for(provider, kind):
    fields = PROVIDER_FIELDS.get(provider, {}).get(kind)
    if not fields:
        return []
    supported = set(fields.split()) | {"provider", "region"}
    return [f for f in FIELDS[kind] if f in supported]


EXTRA_PREFIX = "extra:"
TEXT_TYPES = {"char", "text"}
UNSUPPORTED_TYPES = {"password", "date", "time", "datetime", "json", "enum_multi"}
SENSITIVE = re.compile(r"password|passwd|secret|token|credential|privatekey|accesskey|apikey|userdata|"
                       r"authorization|kubeconfig|connectionstring|certificate|keymaterial|authdata", re.I)


def valid_extra(name):
    return bool(re.fullmatch(r"(?:tag[.])?[A-Za-z][A-Za-z0-9_-]{0,63}", name)
                and not SENSITIVE.search(re.sub(r"[^a-zA-Z0-9]", "", name)))


def extra_names(mapping):
    return [code[len(EXTRA_PREFIX):] for code, dest in mapping.items()
            if dest and code.startswith(EXTRA_PREFIX) and valid_extra(code[len(EXTRA_PREFIX):])]


class SyncError(Exception):
    """只使用可安全展示的固定描述，原始 SDK 异常不得回传。"""


def validate_endpoint(endpoint):
    url = urlsplit(endpoint)
    if (url.scheme != "https" or not url.hostname or url.username or url.password
            or url.query or url.fragment):
        raise SyncError("请填写有效的 HTTPS 服务地址，且不要包含账号、密码、查询参数或锚点")


def parse_networks(values):
    try:
        return [ipaddress.ip_network(v, strict=True) for v in values]
    except (TypeError, ValueError):
        raise ValidationError("请填写有效的 CIDR 网络地址")


def inventory_rows(source, rows, mapping=None):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 5000:
        raise ValidationError("请提交 1 至 5000 条管理平台清单")
    included, excluded = parse_networks(source.networks), parse_networks(source.excluded)
    allowed = set(FIELDS["physical_machine"]) | set(extra_names(mapping or {}))
    result = []
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict) or set(row) - allowed:
            raise ValidationError(f"第 {index} 行包含不支持的字段")
        if any(not isinstance(v, str) or len(v) > 200 for v in row.values()):
            raise ValidationError(f"第 {index} 行请使用不超过 200 字符的文本")
        try:
            addr = ipaddress.ip_address(row.get("bmc_ip", "").strip())
        except ValueError:
            raise ValidationError(f"第 {index} 行管理地址无效")
        if (addr.is_loopback or addr.is_link_local or addr.is_multicast or addr.is_unspecified
                or getattr(addr, "scope_id", None)):
            raise ValidationError(f"第 {index} 行需要外部管理地址")
        if not any(addr in n for n in included) or any(addr in n for n in excluded):
            raise ValidationError(f"第 {index} 行不在允许的管理网段内")
        result.append({**{k: v.strip() for k, v in row.items() if v.strip()},
                       "bmc_ip": str(addr)})
    return result


def first(values):
    return next(iter(values or []), None)


def groups(values):
    return ",".join(sorted({str(x) for x in values or [] if x}))


def normalize(source, kind, attrs, mapping=None):
    attrs = dict(attrs)
    if kind != "physical_machine":
        attrs["provider"] = "private" if source.provider == "openstack" else source.provider
        # 多地域采集时记录已标注所属地域，单地域保持数据源配置。
        attrs["region"] = attrs.get("region") or source.region
    if kind == "cloud_vm":
        state = str(attrs.get("status")).lower()
        attrs["status"] = {
            "active": "running", "running": "running", "shutoff": "stopped",
            "stopped": "stopped", "pending": "creating", "build": "creating",
            "creating": "creating", "terminated": "released", "deleted": "released",
        }.get(state)
    elif kind in ("vpc", "subnet"):
        attrs["status"] = {
            "active": "available", "available": "available", "ok": "available",
            "down": "unavailable", "error": "unavailable", "unavailable": "unavailable",
        }.get(str(attrs.get("status")).lower())
    elif kind == "security_group":
        attrs["type"] = {"normal": "normal", "enterprise": "enterprise"}.get(
            str(attrs.get("type")).lower())
    result = {k: v for k, v in attrs.items() if k in FIELDS[kind] and v not in (None, "")}
    for name in extra_names(mapping or {}):
        code = EXTRA_PREFIX + name
        if name == "account":
            value = source.account
        elif name == "source_name":
            value = source.name
        else:
            value = attrs.get(code, attrs.get(name))
        if isinstance(value, (str, int, float, bool)) and value != "":
            result[code] = value
    return result


def check_identity(actual, source):
    if not actual or str(actual) != source.account:
        raise SyncError("凭证实际所属账号或项目与数据源配置不一致")


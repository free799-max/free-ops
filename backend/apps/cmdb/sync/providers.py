"""只读 SDK 连接器。先核对账号再分页读取，不返回原始 SDK 对象。"""
from collections import defaultdict
from copy import copy
from urllib.parse import urlsplit
import ipaddress
import json

from apps.secret.services import resolve_value
from .catalog import EXTRA_PREFIX, extra_names, SyncError, validate_endpoint, check_identity, first, groups, parse_networks
from ..models import split_regions


def collect(run):
    source = run.plan.source
    if source.provider == "inventory":
        for row in run.input_rows:
            yield "physical_machine", row
        return
    secret = source.secret
    key = secret and secret.metadata.get("access_key_id")
    if source.provider == "netbox":
        if not secret or secret.secret_type != "api_token":
            raise SyncError("NetBox 需要 API 令牌")
    elif not key or secret.secret_type != "access_key":
        raise SyncError("请配置有效的云访问密钥")
    value = resolve_value(f"secret://{secret.pk}", operator=run.operator,
                          source=f"cmdb:sync:{source.pk}:run:{run.pk}")
    if not value:
        raise SyncError("凭证内容为空")
    connector = CONNECTORS[source.provider]
    # 多地域数据源逐地域采集，并为每条记录标注所属地域。
    # 后续 normalize/identity 按记录地域构造单地域作用域。
    for region in split_regions(source.region):
        scoped = copy(source)
        scoped.region = region
        scoped.extra_fields = {kind: extra_names(rules) for kind, rules in
                               getattr(run, "revision", {}).get("mapping", {}).items()}
        for kind, attrs in connector(scoped, run.plan.kinds, key, value):
            yield kind, attrs if kind == "physical_machine" else {**attrs, "region": region}


def extra_values(source, kind, item):
    """只取规则明确选择的标量，原始响应、嵌套对象和未选择的标签不进入批次。"""
    names = [name for name in getattr(source, "extra_fields", {}).get(kind, [])
             if name not in ("account", "source_name")]
    if not names:
        return {}
    if isinstance(item, dict):
        raw = item
    elif source.provider == "aliyun":
        raw = item.to_map()
    elif source.provider == "tencent":
        raw = json.loads(item.to_json_string())
    else:
        raw = item.to_dict()
    tags = raw.get("Tags") or raw.get("TagSet") or raw.get("tags") or []
    if isinstance(tags, dict):
        tags = tags.get("Tag") or []
    tag_values = {}
    for tag in tags:
        if isinstance(tag, dict):
            tag_values[tag.get("Key", tag.get("TagKey"))] = tag.get("Value", tag.get("TagValue"))
        elif isinstance(tag, str) and "=" in tag:
            key, value = tag.split("=", 1)
            tag_values[key] = value
    result = {}
    for name in names:
        if name.startswith("tag."):
            value = tag_values.get(name[4:])
        elif source.provider == "netbox" and name not in raw:
            value = (raw.get("custom_fields") or {}).get(name)
        else:
            value = raw.get(name)
        if isinstance(value, (str, int, float, bool)) and value != "":
            result[EXTRA_PREFIX + name] = value
    return result


def numbered_pages(fetch):
    offset = 0
    total = None
    while True:
        items, count = fetch(offset)
        if count is None or (total is not None and count != total):
            raise SyncError("分页总量变化，请重新采集")
        total = count
        offset += len(items)
        if offset > total or (not items and offset < total):
            raise SyncError("分页不完整，请重新采集")
        yield from items
        if offset == total:
            break


def count_or_none(values):
    return len(values) if values is not None else None


def rule_counts(rules):
    if rules is None:
        return {}
    directions = [r.get("direction") if isinstance(r, dict) else r.direction for r in rules]
    return dict(rule_count=len(rules), inbound_rule_count=directions.count("ingress"),
                outbound_rule_count=directions.count("egress"))


def aliyun(source, kinds, key, value):
    from alibabacloud_tea_openapi.models import Config
    from alibabacloud_sts20150401.client import Client as Sts
    from alibabacloud_ecs20140526 import models as ecs
    from alibabacloud_ecs20140526.client import Client as Ecs
    from alibabacloud_vpc20160428 import models as vpc
    from alibabacloud_vpc20160428.client import Client as Vpc

    region = source.region
    config = Config(access_key_id=key, access_key_secret=value, region_id=region,
                    connect_timeout=5000, read_timeout=30000)
    check_identity(Sts(config).get_caller_identity().body.account_id, source)
    compute, network = Ecs(config), Vpc(config)

    def network_page(offset):
        if offset % 50:
            raise SyncError("网络分页长度异常")
        args = dict(region_id=region, page_number=offset // 50 + 1, page_size=50)
        if kind == "vpc":
            body = network.describe_vpcs(vpc.DescribeVpcsRequest(**args)).body
            items = body.vpcs and body.vpcs.vpc
        else:
            body = network.describe_vswitches(vpc.DescribeVSwitchesRequest(**args)).body
            items = body.v_switches and body.v_switches.v_switch
        return items or [], body.total_count

    for kind in kinds:
        if kind in ("vpc", "subnet"):
            for item in numbered_pages(network_page):
                if kind == "vpc":
                    yield kind, dict(**extra_values(source, kind, item),
                                     vpc_id=item.vpc_id, name=item.vpc_name, cidr=item.cidr_block,
                                     ipv6_cidr=item.ipv_6cidr_block, is_default=item.is_default,
                                     status=item.status, description=item.description,
                                     subnet_count=count_or_none(item.v_switch_ids and item.v_switch_ids.v_switch_id),
                                     route_table_count=count_or_none(
                                         item.router_table_ids and item.router_table_ids.router_table_ids))
                else:
                    yield kind, dict(**extra_values(source, kind, item),
                                     subnet_id=item.v_switch_id, name=item.v_switch_name,
                                     cidr=item.cidr_block, vpc=item.vpc_id, zone=item.zone_id,
                                     ipv6_cidr=item.ipv_6cidr_block, status=item.status,
                                     available_ip_count=item.available_ip_address_count, description=item.description)
            continue
        token, seen = None, set()
        while True:
            args = dict(region_id=region, max_results=100, next_token=token)
            if kind == "security_group":
                page = compute.describe_security_groups(ecs.DescribeSecurityGroupsRequest(**args)).body
                for x in page.security_groups.security_group or []:
                    yield kind, dict(**extra_values(source, kind, x),
                                     sg_id=x.security_group_id, name=x.security_group_name, vpc=x.vpc_id,
                                     type=x.security_group_type, rule_count=x.rule_count,
                                     instance_count=x.ecs_count, description=x.description)
            else:
                page = compute.describe_instances(ecs.DescribeInstancesRequest(**args)).body
                for x in page.instances.instance or []:
                    net = x.vpc_attributes
                    ips = net and net.private_ip_address
                    yield kind, dict(**extra_values(source, kind, x),
                        instance_id=x.instance_id, name=x.instance_name, zone=x.zone_id,
                        status=x.status, flavor=x.instance_type, os=x.osname, image=x.image_id,
                        cpu=x.cpu, memory_gb=x.memory / 1024 if x.memory else None,
                        vpc=net and net.vpc_id, subnet=net and net.v_switch_id,
                        private_ip=first(ips and ips.ip_address) or first(x.inner_ip_address and x.inner_ip_address.ip_address),
                        public_ip=(x.eip_address and x.eip_address.ip_address) or first(x.public_ip_address and x.public_ip_address.ip_address),
                        security_group=groups(x.security_group_ids and x.security_group_ids.security_group_id))
            token = page.next_token
            if not token:
                break
            if token in seen:
                raise SyncError("重复分页标识")
            seen.add(token)


def tencent(source, kinds, key, value):
    from tencentcloud.common.credential import Credential
    from tencentcloud.sts.v20180813 import sts_client, models as sts
    from tencentcloud.cvm.v20170312 import cvm_client, models as cvm
    from tencentcloud.vpc.v20170312 import vpc_client, models as vpc

    cred = Credential(key, value)
    identity = sts_client.StsClient(cred, source.region).GetCallerIdentity(sts.GetCallerIdentityRequest())
    check_identity(identity.AccountId, source)
    compute = cvm_client.CvmClient(cred, source.region)
    network = vpc_client.VpcClient(cred, source.region)
    specs = {
        "cloud_vm": (compute.DescribeInstances, cvm.DescribeInstancesRequest, "InstanceSet"),
        "security_group": (network.DescribeSecurityGroups, vpc.DescribeSecurityGroupsRequest, "SecurityGroupSet"),
        "vpc": (network.DescribeVpcs, vpc.DescribeVpcsRequest, "VpcSet"),
        "subnet": (network.DescribeSubnets, vpc.DescribeSubnetsRequest, "SubnetSet"),
    }

    def fetch(offset):
        method, request, field = specs[kind]
        req = request()
        req.Offset, req.Limit = (offset, 50) if kind == "cloud_vm" else (str(offset), "50")
        page = method(req)
        return getattr(page, field) or [], page.TotalCount

    for kind in kinds:
        for x in numbered_pages(fetch):
            if kind == "cloud_vm":
                net = x.VirtualPrivateCloud
                disks = x.DataDisks
                disk_size = None
                if disks is not None and all(d.DiskSize is not None for d in disks):
                    disk_size = sum(d.DiskSize for d in disks)
                yield kind, dict(**extra_values(source, kind, x),
                                 instance_id=x.InstanceId, name=x.InstanceName, status=x.InstanceState,
                                 flavor=x.InstanceType, cpu=x.CPU, memory_gb=x.Memory,
                                 system_disk_gb=x.SystemDisk and x.SystemDisk.DiskSize, data_disk_gb=disk_size,
                                 zone=x.Placement and x.Placement.Zone, image=x.ImageId, os=x.OsName,
                                 private_ip=first(x.PrivateIpAddresses), public_ip=first(x.PublicIpAddresses),
                                 vpc=net and net.VpcId, subnet=net and net.SubnetId,
                                 security_group=groups(x.SecurityGroupIds))
            elif kind == "vpc":
                yield kind, dict(**extra_values(source, kind, x),
                                 vpc_id=x.VpcId, name=x.VpcName, cidr=x.CidrBlock,
                                 ipv6_cidr=x.Ipv6CidrBlock, is_default=x.IsDefault)
            elif kind == "subnet":
                yield kind, dict(**extra_values(source, kind, x),
                                 subnet_id=x.SubnetId, name=x.SubnetName,
                                 cidr=x.CidrBlock, zone=x.Zone, vpc=x.VpcId,
                                 ipv6_cidr=x.Ipv6CidrBlock, available_ip_count=x.AvailableIpAddressCount)
            else:
                yield kind, dict(**extra_values(source, kind, x),
                                 sg_id=x.SecurityGroupId, name=x.SecurityGroupName,
                                 description=x.SecurityGroupDesc)


def huawei(source, kinds, key, value):
    from huaweicloudsdkcore.auth.credentials import BasicCredentials, GlobalCredentials
    from huaweicloudsdkecs import v2 as ecs
    from huaweicloudsdkecs.v2.region.ecs_region import EcsRegion
    from huaweicloudsdkiam import v3 as iam
    from huaweicloudsdkiam.v3.region.iam_region import IamRegion
    from huaweicloudsdkvpc import v2 as vpc
    from huaweicloudsdkvpc.v2.region.vpc_region import VpcRegion

    def client(cls, region, credentials):
        return cls.new_builder().with_credentials(credentials).with_region(region.value_of(source.region)).build()

    identity = client(iam.IamClient, IamRegion, GlobalCredentials(key, value))
    projects = identity.keystone_list_auth_projects(iam.KeystoneListAuthProjectsRequest()).projects
    if not any(p.id == source.account and p.enabled and
               (p.name == source.region or p.name.startswith(source.region + "_")) for p in projects):
        raise SyncError("凭证未授权指定区域的 IAM 项目")
    compute = client(ecs.EcsClient, EcsRegion, BasicCredentials(key, value, source.account))
    network = client(vpc.VpcClient, VpcRegion, BasicCredentials(key, value, source.account))
    specs = {
        "vpc": (network.list_vpcs, vpc.ListVpcsRequest, "vpcs"),
        "subnet": (network.list_subnets, vpc.ListSubnetsRequest, "subnets"),
        "security_group": (network.list_security_groups, vpc.ListSecurityGroupsRequest, "security_groups"),
        "cloud_vm": (compute.list_servers_details, ecs.ListServersDetailsRequest, "servers"),
    }
    for kind in kinds:
        method, request, field = specs[kind]
        marker, seen = None, set()
        while True:
            page = getattr(method(request(limit=50, marker=marker)), field) or []
            for x in page:
                if kind == "cloud_vm":
                    addrs = [ip for values in (x.addresses or {}).values() for ip in values]
                    fixed = [ip for ip in addrs if ip.os_ext_ip_stype == "fixed"]
                    fixed.sort(key=lambda ip: not ip.primary)
                    yield kind, dict(**extra_values(source, kind, x),
                                     instance_id=x.id, name=x.name, status=x.status,
                                     cpu=x.flavor and x.flavor.vcpus,
                                     memory_gb=float(x.flavor.ram) / 1024 if x.flavor and x.flavor.ram else None,
                                     flavor=x.flavor and x.flavor.id, image=x.image and x.image.id,
                                     zone=x.os_ext_a_zavailability_zone, vpc=first(x.addresses),
                                     private_ip=fixed[0].addr if fixed else None,
                                     public_ip=first(ip.addr for ip in addrs if ip.os_ext_ip_stype == "floating"),
                                     security_group=groups(s.id for s in x.security_groups or []))
                elif kind == "vpc":
                    yield kind, dict(**extra_values(source, kind, x),
                                     vpc_id=x.id, name=x.name, cidr=x.cidr,
                                     status=x.status, description=x.description)
                elif kind == "subnet":
                    yield kind, dict(**extra_values(source, kind, x),
                                     subnet_id=x.id, name=x.name, cidr=x.cidr, gateway=x.gateway_ip,
                                     zone=x.availability_zone, vpc=x.vpc_id,
                                     status=x.status, ipv6_cidr=x.cidr_v6, description=x.description,
                                     available_ip_count=x.available_ip_address_count)
                else:
                    yield kind, dict(**extra_values(source, kind, x),
                                     sg_id=x.id, name=x.name, vpc=x.vpc_id,
                                     description=x.description, **rule_counts(x.security_group_rules))
            if len(page) < 50:
                break
            marker = page[-1].id
            if not marker or marker in seen:
                raise SyncError("分页游标异常")
            seen.add(marker)


def aws(source, kinds, key, value):
    import boto3
    from botocore.config import Config

    session = boto3.Session(aws_access_key_id=key, aws_secret_access_key=value,
                            region_name=source.region)
    config = Config(connect_timeout=5, read_timeout=30, retries={"max_attempts": 3},
                    ignore_configured_endpoint_urls=True)
    check_identity(session.client("sts", config=config).get_caller_identity()["Account"], source)
    ec2 = session.client("ec2", config=config)
    specs = {"cloud_vm": ("describe_instances", "Reservations"), "vpc": ("describe_vpcs", "Vpcs"),
             "subnet": ("describe_subnets", "Subnets"), "security_group": ("describe_security_groups", "SecurityGroups")}
    for kind in kinds:
        method, field = specs[kind]
        for page in ec2.get_paginator(method).paginate():
            items = page[field]
            if kind == "cloud_vm":
                items = [i for reservation in items for i in reservation["Instances"]]
            for x in items:
                name = first(t["Value"] for t in x.get("Tags", []) if t["Key"] == "Name")
                if kind == "cloud_vm":
                    yield kind, dict(**extra_values(source, kind, x),
                                     instance_id=x["InstanceId"], name=name, status=x["State"]["Name"],
                                     flavor=x.get("InstanceType"), image=x.get("ImageId"),
                                     zone=x.get("Placement", {}).get("AvailabilityZone"),
                                     private_ip=x.get("PrivateIpAddress"), public_ip=x.get("PublicIpAddress"),
                                     vpc=x.get("VpcId"), subnet=x.get("SubnetId"),
                                     security_group=groups(g["GroupId"] for g in x.get("SecurityGroups", [])))
                elif kind == "vpc":
                    yield kind, dict(**extra_values(source, kind, x),
                                     vpc_id=x["VpcId"], name=name, cidr=x.get("CidrBlock"),
                                     status=x.get("State"), is_default=x.get("IsDefault"))
                elif kind == "subnet":
                    yield kind, dict(**extra_values(source, kind, x),
                                     subnet_id=x["SubnetId"], name=name, cidr=x.get("CidrBlock"),
                                     zone=x.get("AvailabilityZone"), vpc=x["VpcId"],
                                     status=x.get("State"), available_ip_count=x.get("AvailableIpAddressCount"))
                else:
                    yield kind, dict(**extra_values(source, kind, x),
                                     sg_id=x["GroupId"], name=name or x.get("GroupName"), vpc=x.get("VpcId"),
                                     description=x.get("Description"))


def openstack(source, kinds, key, value):
    import requests
    from keystoneauth1.identity.v3 import ApplicationCredential
    from keystoneauth1.session import Session
    from openstack.connection import Connection

    validate_endpoint(source.endpoint)

    class HttpsSession(requests.Session):
        def send(self, request, **kwargs):
            url = urlsplit(request.url)
            if url.scheme != "https" or url.username or url.password:
                raise SyncError("OpenStack 服务地址必须使用 HTTPS，且不能包含账号或密码")
            return super().send(request, **kwargs)

    auth = ApplicationCredential(auth_url=source.endpoint, application_credential_id=key,
                                 application_credential_secret=value)
    with HttpsSession() as http:
        session = Session(auth=auth, session=http, timeout=30, verify=True)
        check_identity(session.get_project_id(), source)
        with Connection(session=session, region_name=source.region) as conn:
            if "vpc" in kinds:
                for x in conn.network.networks():
                    yield "vpc", dict(**extra_values(source, "vpc", x),
                                      vpc_id=x.id, name=x.name,
                                      status=x.status, subnet_count=count_or_none(x.subnet_ids),
                                      description=x.description)
            if "subnet" in kinds:
                for x in conn.network.subnets():
                    yield "subnet", dict(**extra_values(source, "subnet", x),
                                         subnet_id=x.id, name=x.name, cidr=x.cidr,
                                         gateway=x.gateway_ip, vpc=x.network_id,
                                         description=x.description)
            if "security_group" in kinds:
                for x in conn.network.security_groups():
                    yield "security_group", dict(**extra_values(source, "security_group", x),
                                                 sg_id=x.id, name=x.name,
                                                 description=x.description, **rule_counts(x.security_group_rules))
            if "cloud_vm" not in kinds:
                return
            ports = defaultdict(list)
            for p in conn.network.ports(project_id=source.account):
                if (p.device_owner or "").startswith("compute:"):
                    ports[p.device_id].append(p)
            for x in conn.compute.servers(details=True):
                interfaces = sorted(ports[x.id], key=lambda p: p.id)
                addresses = [ip for values in (x.addresses or {}).values() for ip in values]
                fixed = [ip for p in interfaces for ip in p.fixed_ips or []]
                flavor = x.flavor or {}
                yield "cloud_vm", dict(**extra_values(source, "cloud_vm", x),
                    instance_id=x.id, name=x.name, zone=x.availability_zone, status=x.status,
                    cpu=flavor.get("vcpus"), memory_gb=float(flavor["ram"]) / 1024 if flavor.get("ram") else None,
                    flavor=flavor.get("id") or flavor.get("original_name"), image=(x.image or {}).get("id"),
                    private_ip=first(ip.get("ip_address") for ip in fixed),
                    public_ip=first(ip["addr"] for ip in addresses if ip.get("OS-EXT-IPS:type") == "floating"),
                    vpc=groups(p.network_id for p in interfaces),
                    subnet=groups(ip.get("subnet_id") for ip in fixed),
                    security_group=groups(g for p in interfaces for g in p.security_group_ids or []))


def netbox(source, kinds, key, value):
    """只读取指定站点登记的带外地址，不访问设备本身。"""
    import requests

    validate_endpoint(source.endpoint)
    allowed, excluded = parse_networks(source.networks), parse_networks(source.excluded)
    scheme = "Bearer" if value.startswith("nbt_") else "Token"

    def fetch(offset):
        response = requests.get(
            source.endpoint + "/api/dcim/devices/",
            params={"site": source.account, "limit": 100, "offset": offset, "ordering": "id"},
            headers={"Authorization": f"{scheme} {value}", "Accept": "application/json"},
            timeout=(5, 30), allow_redirects=False,
        )
        if response.status_code != 200:
            raise SyncError(f"NetBox 设备清单读取失败（HTTP {response.status_code}）")
        payload = response.json()
        return payload["results"], payload["count"]

    for device in numbered_pages(fetch):
        if device.get("site", {}).get("slug") != source.account:
            raise SyncError("NetBox 返回了非授权站点的记录")
        oob = device.get("oob_ip") or {}
        if not oob.get("address"):
            continue
        addr = ipaddress.ip_interface(oob["address"]).ip
        if (addr.is_link_local or addr.is_loopback or addr.is_multicast or addr.is_unspecified
                or not any(addr in n for n in allowed) or any(addr in n for n in excluded)):
            continue
        hardware = device.get("device_type") or {}
        yield "physical_machine", dict(**extra_values(source, "physical_machine", device),
            sn=(device.get("serial") or "").strip(), bmc_ip=str(addr),
            manufacturer=(hardware.get("manufacturer") or {}).get("name"), model_no=hardware.get("model"),
        )


CONNECTORS = {"netbox": netbox, "aliyun": aliyun, "tencent": tencent, "huawei": huawei, "aws": aws, "openstack": openstack}

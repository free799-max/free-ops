"""使用已安装 SDK 的对象或离线响应，禁止请求真实云账号。"""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from .sync import providers
from .sync.catalog import SyncError, fields_for, normalize


class ConnectorTests(SimpleTestCase):
    source = SimpleNamespace(account="123", region="cn-north-4",
                             endpoint="https://keystone.example.com/v3")

    def setUp(self):
        block = patch("socket.getaddrinfo", side_effect=AssertionError("SDK 单测不得联网"))
        block.start()
        self.addCleanup(block.stop)

    def test_aliyun_paging(self):
        from alibabacloud_ecs20140526.client import Client
        from alibabacloud_ecs20140526.models import DescribeInstancesResponse
        from alibabacloud_sts20150401.client import Client as Sts
        from alibabacloud_vpc20160428.client import Client as Vpc
        from alibabacloud_vpc20160428.models import DescribeVSwitchesResponse
        pages = [DescribeInstancesResponse().from_map({"body": {
            "NextToken": cursor, "Instances": {"Instance": [{"InstanceId": name, "VpcAttributes": {
                "PrivateIpAddress": {"IpAddress": ["10.1.0.2"]}, "VSwitchId": "s"}}]}}})
            for cursor, name in [("next", "i-1"), (None, "i-2")]]
        subnets = DescribeVSwitchesResponse().from_map({"body": {
            "TotalCount": 1, "VSwitches": {"VSwitch": [{"VSwitchId": "s", "VpcId": "v"}]}}})
        with patch.object(Sts, "get_caller_identity") as identity, patch.object(
                Client, "describe_instances", side_effect=pages) as get, patch.object(
                Vpc, "describe_vswitches", return_value=subnets):
            identity.return_value.body.account_id = "123"
            result = list(providers.aliyun(self.source, ["subnet", "cloud_vm"], "id", "secret"))
            self.assertEqual(get.call_args.args[0].next_token, "next")
            self.assertEqual(result[0][1]["subnet_id"], "s")
            self.assertEqual(result[2][1]["private_ip"], "10.1.0.2")

    def test_aliyun_network_mapping(self):
        from alibabacloud_ecs20140526.client import Client
        from alibabacloud_ecs20140526.models import DescribeSecurityGroupsResponse
        from alibabacloud_sts20150401.client import Client as Sts
        from alibabacloud_vpc20160428.client import Client as Vpc
        from alibabacloud_vpc20160428.models import DescribeVpcsResponse, DescribeVSwitchesResponse
        network = DescribeVpcsResponse().from_map({"body": {"TotalCount": 1, "Vpcs": {"Vpc": [{
            "VpcId": "v", "IsDefault": False, "VSwitchIds": {"VSwitchId": ["s"]},
            "RouterTableIds": {"RouterTableIds": ["r1", "r2"]}, "Status": "Available"}]}}})
        subnet = DescribeVSwitchesResponse().from_map({"body": {"TotalCount": 1, "VSwitches": {"VSwitch": [{
            "VSwitchId": "s", "VpcId": "v", "Ipv6CidrBlock": "2001:db8::/64", "AvailableIpAddressCount": 0}]}}})
        group = DescribeSecurityGroupsResponse().from_map({"body": {"SecurityGroups": {"SecurityGroup": [{
            "SecurityGroupId": "sg", "SecurityGroupType": "enterprise", "RuleCount": 6, "EcsCount": 2}]}}})
        source = SimpleNamespace(provider="aliyun", account="123", region="cn-hangzhou")
        with patch.object(Sts, "get_caller_identity") as identity, patch.object(
                Vpc, "describe_vpcs", return_value=network), patch.object(
                Vpc, "describe_vswitches", return_value=subnet), patch.object(
                Client, "describe_security_groups", return_value=group):
            identity.return_value.body.account_id = "123"
            rows = {}
            for kind, row in providers.aliyun(source, ["vpc", "subnet", "security_group"], "id", "secret"):
                rows[kind] = normalize(source, kind, row)
                self.assertEqual(set(row) | ({"provider", "region"} if kind != "subnet" else set()),
                                 set(fields_for("aliyun", kind)))
        self.assertFalse(rows["vpc"]["is_default"])
        self.assertEqual(rows["vpc"]["status"], "available")
        self.assertEqual(rows["vpc"]["subnet_count"], 1)
        self.assertEqual(rows["vpc"]["route_table_count"], 2)
        self.assertEqual(rows["subnet"]["available_ip_count"], 0)
        self.assertEqual(rows["subnet"]["ipv6_cidr"], "2001:db8::/64")
        self.assertEqual(rows["security_group"]["type"], "enterprise")
        self.assertEqual(rows["security_group"]["rule_count"], 6)
        self.assertEqual(rows["security_group"]["instance_count"], 2)

    def test_tencent(self):
        from tencentcloud.sts.v20180813.sts_client import StsClient
        from tencentcloud.cvm.v20170312.cvm_client import CvmClient
        from tencentcloud.cvm.v20170312.models import DescribeInstancesResponse
        response = DescribeInstancesResponse()
        response.from_json_string('{"TotalCount":1,"InstanceSet":[{"InstanceId":"ins-1","CPU":2,'
                                  '"SystemDisk":{"DiskSize":40},"DataDisks":[{"DiskSize":20},{"DiskSize":50}]}]}')
        with patch.object(StsClient, "GetCallerIdentity") as get, patch.object(
                CvmClient, "DescribeInstances", return_value=response):
            get.return_value.AccountId = "123"
            result = list(providers.tencent(self.source, ["cloud_vm"], "id", "secret"))
            self.assertEqual(result[0][1]["cpu"], 2)
            self.assertEqual(result[0][1]["system_disk_gb"], 40)
            self.assertEqual(result[0][1]["data_disk_gb"], 70)

    def test_huawei(self):
        from huaweicloudsdkiam.v3 import IamClient, AuthProjectResult
        from huaweicloudsdkecs.v2 import EcsClient, ServerDetail, ServerAddress, ServerFlavor
        addr = ServerAddress(addr="10.0.0.1", os_ext_ip_stype="fixed")
        server = ServerDetail(id="s", name="server", addresses={"vpc1": [addr]},
                              flavor=ServerFlavor(vcpus="4", ram="8192"))
        with patch("huaweicloudsdkcore.auth.credentials.GlobalCredentials.process_auth_params",
                   autospec=True, side_effect=lambda credentials, *args: credentials), patch.object(
                IamClient, "keystone_list_auth_projects") as iam, patch.object(
                EcsClient, "list_servers_details") as get:
            iam.return_value.projects = [AuthProjectResult(id="123", name=self.source.region, enabled=True)]
            get.return_value.servers = [server]
            result = list(providers.huawei(self.source, ["cloud_vm"], "id", "secret"))
            self.assertEqual(result[0][1]["private_ip"], "10.0.0.1")
            self.assertEqual(result[0][1]["memory_gb"], 8)

    def test_aws_identity_and_instances(self):
        with patch("boto3.Session") as sdk:
            client = sdk.return_value.client.return_value
            client.get_caller_identity.return_value = {"Account": "999"}
            with self.assertRaises(SyncError):
                list(providers.aws(self.source, ["cloud_vm"], "id", "secret"))
            client.get_paginator.assert_not_called()
            client.get_caller_identity.return_value = {"Account": "123"}
            vm = {"InstanceId": "i-1", "State": {"Name": "running"},
                  "Tags": [{"Key": "Name", "Value": "web"}]}
            client.get_paginator.return_value.paginate.return_value = [{"Reservations": [{"Instances": [vm]}]}]
            result = list(providers.aws(self.source, ["cloud_vm"], "id", "secret"))
            self.assertEqual(result[0][1]["name"], "web")

    def test_openstack_ports_and_project(self):
        from openstack.network.v2.port import Port
        from openstack.compute.v2.server import Server
        server = Server(id="vm", name="node", status="ACTIVE", addresses={})
        port = Port(id="p1", network_id="net", device_owner="compute:nova", device_id="vm",
                    fixed_ips=[dict(subnet_id="s", ip_address="10.0.0.3")], security_group_ids=["sg"])
        conn = MagicMock()
        conn.network.ports.return_value = [port]
        conn.compute.servers.return_value = [server]
        with patch("keystoneauth1.session.Session.get_project_id", return_value="123"), patch(
                "openstack.connection.Connection") as connect:
            connect.return_value.__enter__.return_value = conn
            result = list(providers.openstack(self.source, ["cloud_vm"], "id", "secret"))
            self.assertEqual(result[0][1]["security_group"], "sg")
            self.assertEqual(result[0][1]["subnet"], "s")

    def test_security_group_counts(self):
        from huaweicloudsdkvpc.v2 import SecurityGroupRule
        for rule in ({"direction": "ingress"}, SecurityGroupRule(direction="ingress")):
            self.assertEqual(providers.rule_counts([rule]), {
                "inbound_rule_count": 1, "outbound_rule_count": 0, "rule_count": 1})
        self.assertEqual(providers.rule_counts(None), {})

    def test_collect_iterates_regions_with_isolated_scope(self):
        source = SimpleNamespace(
            pk=7, provider="aliyun", region="cn-beijing, cn-hangzhou",
            secret=SimpleNamespace(pk=3, secret_type="access_key",
                                   metadata={"access_key_id": "id"}))
        run = SimpleNamespace(pk=11, operator=None,
                              plan=SimpleNamespace(source=source, kinds=["cloud_vm"]))
        seen = []

        def connector(scoped, kinds, key, value):
            seen.append(scoped.region)
            yield "cloud_vm", {"instance_id": "i-" + scoped.region}

        with patch.dict(providers.CONNECTORS, {"aliyun": connector}), patch.object(
                providers, "resolve_value", return_value="secret"):
            rows = list(providers.collect(run))
        self.assertEqual(seen, ["cn-beijing", "cn-hangzhou"])
        self.assertEqual([r[1]["instance_id"] for r in rows],
                         ["i-cn-beijing", "i-cn-hangzhou"])
        # 浅拷贝不污染数据源本身，后续 normalize/identity 仍按单地域工作
        self.assertEqual(source.region, "cn-beijing, cn-hangzhou")

"""为 CMDB 各模型批量生成真实可信的演示实例及关联关系。

幂等：以各模型的 name 字段值判断是否已存在，存在则跳过并复用；
--clear 会先清空全部实例与关系再重新生成。

用法：
    python manage.py seed_cmdb_data
    python manage.py seed_cmdb_data --clear
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.cmdb.models import (
    AssetInstance,
    AssetModel,
    InstanceRelation,
    InstanceValue,
    ModelRelation,
    ModelRelationBinding,
)
from apps.cmdb.serializers import validate_instance_data


class Command(BaseCommand):
    help = "为 CMDB 各模型批量生成真实可信的演示数据及关联关系（幂等）"

    def add_arguments(self, parser):
        parser.add_argument(
            "--clear", action="store_true",
            help="清空全部实例与实例关系后重新生成",
        )

    # ------------------------------------------------------------------
    def handle(self, *args, **options):
        self.admin = get_user_model().objects.filter(is_superuser=True).first()
        self.models = {m.code: m for m in AssetModel.objects.all()}
        self.fields = {
            m.code: {f.code: f for f in m.fields.filter(is_active=True)}
            for m in self.models.values()
        }
        self.relations = {r.code: r for r in ModelRelation.objects.all()}
        self.inst = {}          # model_code -> {key: instance}
        self.created = self.skipped = 0
        self.rel_created = self.rel_skipped = 0

        with transaction.atomic():
            if options["clear"]:
                rel_deleted, _ = InstanceRelation.objects.all().delete()
                inst_deleted, _ = AssetInstance.objects.all().delete()
                self.stdout.write(f"已清空：实例 {inst_deleted}，关系 {rel_deleted}")

            self.seed_base()        # region / project / flavor
            self.seed_idc()         # idc / rack / physical_machine / vm
            self.seed_network()     # vpc / subnet / security_group / slb
            self.seed_cloud_vm()
            self.seed_k8s()
            self.seed_middleware()  # mysql / redis / mongo / kafka / rabbitmq / es
            self.seed_system()

        self.stdout.write(self.style.SUCCESS(
            f"完成：实例新增 {self.created}、复用 {self.skipped}；"
            f"关系新增 {self.rel_created}、复用 {self.rel_skipped}"
        ))

    # ------------------------------------------------------------------
    # 工具
    # ------------------------------------------------------------------
    def create(self, model_code, key, data):
        """按 name 判重创建实例，返回实例。key 供后续建立关系时引用。"""
        model = self.models[model_code]
        existing = AssetInstance.objects.filter(
            model=model,
            values__field__code="name",
            values__value_char=data["name"],
        ).first()
        if existing is not None:
            self.inst.setdefault(model_code, {})[key] = existing
            self.skipped += 1
            return existing
        cleaned = validate_instance_data(model, data)
        instance = AssetInstance.objects.create(
            model=model, created_by=self.admin, updated_by=self.admin,
        )
        fields = self.fields[model_code]
        values = []
        for code, value in cleaned.items():
            if value is None:
                continue
            obj = InstanceValue(instance=instance, field=fields[code])
            obj.value = value
            values.append(obj)
        InstanceValue.objects.bulk_create(values)
        self.inst.setdefault(model_code, {})[key] = instance
        self.created += 1
        return instance

    def get(self, model_code, key):
        return self.inst[model_code][key]

    def add_conn_fields(self, model_code, data, **fields):
        """追加任务中心连接信息示例字段；模型无对应字段时跳过，保持容错。"""
        known = self.fields.get(model_code, {})
        for code, value in fields.items():
            if code in known:
                data[code] = value
        return data

    def link(self, rel_code, src, tgt):
        """按绑定与基数约束创建实例关系（与接口逻辑一致）。"""
        relation = self.relations[rel_code]
        binding = ModelRelationBinding.objects.filter(
            relation=relation, source_model=src.model, target_model=tgt.model,
        ).first()
        if binding is None:
            raise CommandError(
                f"未定义绑定: {src.model.code} -{rel_code}-> {tgt.model.code}"
            )
        if InstanceRelation.objects.filter(
            relation=relation, source=src, target=tgt
        ).exists():
            self.rel_skipped += 1
            return
        C = ModelRelationBinding.Cardinality
        if binding.cardinality in (C.ONE_TO_ONE, C.MANY_TO_ONE):
            if InstanceRelation.objects.filter(
                relation=relation, source=src, target__model=tgt.model
            ).exists():
                raise CommandError(f"基数冲突: {src} 已有 {rel_code} 关系")
        if binding.cardinality in (C.ONE_TO_ONE, C.ONE_TO_MANY):
            if InstanceRelation.objects.filter(
                relation=relation, target=tgt, source__model=src.model
            ).exists():
                raise CommandError(f"基数冲突: {tgt} 已被 {rel_code} 关联")
        InstanceRelation.objects.create(relation=relation, source=src, target=tgt)
        self.rel_created += 1

    # ------------------------------------------------------------------
    # 基础：区域 / 项目 / 规格
    # ------------------------------------------------------------------
    def seed_base(self):
        regions = [
            ("hz", "阿里云-华东1（杭州）", "cn-hangzhou", "aliyun",
             "阿里云华东1地域，电商与中间件主生产地域"),
            ("bj", "阿里云-华北2（北京）", "cn-beijing", "aliyun",
             "阿里云华北2地域，支付与风控业务生产地域"),
            ("sh", "腾讯云-华东（上海）", "ap-shanghai", "tencent",
             "腾讯云上海地域，承载小程序商城与边缘业务"),
            ("hw", "华为云-华北-北京四", "cn-north-4", "huawei",
             "华为云北京四地域，大数据离线计算集群"),
            ("prv", "自建私有云", "private-cloud", "private",
             "公司自建机房与私有云资源池，含测试环境与大数据裸金属"),
        ]
        for key, name, code, provider, desc in regions:
            self.create("region", key, {
                "name": name, "region_code": code, "provider": provider,
                "status": "enabled", "description": desc,
            })

        projects = [
            ("mall", "电商中台", "张伟", "active", "2022-03-01", None,
             "电商平台中台化建设，涵盖订单、商品、库存、营销等核心业务域"),
            ("pay", "支付平台", "王芳", "active", "2022-06-15", None,
             "统一支付网关、清结算与风控能力建设"),
            ("user", "用户中心", "李娜", "active", "2021-11-08", None,
             "统一账号体系、单点登录与权限管理"),
            ("data", "数据平台", "刘洋", "active", "2023-02-20", None,
             "离线/实时数仓、数据集成与任务调度平台"),
            ("ops", "运维监控平台", "陈杰", "active", "2023-05-10", None,
             "监控、告警、日志与 CMDB 一体化运维平台"),
            ("portal", "官网改版", "杨静", "completed", "2024-01-15", "2024-07-31",
             "公司官网重构与 SEO 优化"),
        ]
        for key, name, owner, status, start, end, desc in projects:
            data = {
                "name": name, "owner": owner, "status": status,
                "start_date": start, "description": desc,
            }
            if end:
                data["end_date"] = end
            self.create("project", key, data)

        flavors = [
            ("g7l", "通用型 g7.large", "ecs.g7.large", "aliyun", 2, 8, 40, 5),
            ("g7x", "通用型 g7.xlarge", "ecs.g7.xlarge", "aliyun", 4, 16, 40, 5),
            ("g72x", "通用型 g7.2xlarge", "ecs.g7.2xlarge", "aliyun", 8, 32, 40, 8),
            ("c74x", "计算型 c7.4xlarge", "ecs.c7.4xlarge", "aliyun", 16, 32, 40, 10),
            ("s6l", "标准型 S6.LARGE8", "S6.LARGE8", "tencent", 2, 8, 50, 4),
            ("s62x", "标准型 S6.2XLARGE16", "S6.2XLARGE16", "tencent", 4, 16, 50, 6),
            ("hwc7", "通用计算型 c7.4xlarge.2", "c7.4xlarge.2", "huawei", 16, 32, 40, 9),
        ]
        for key, name, code, provider, cpu, mem, disk, bw in flavors:
            self.create("flavor", key, {
                "name": name, "spec_code": code, "provider": provider,
                "status": "on_sale", "cpu": cpu, "memory_gb": mem,
                "system_disk_gb": disk, "bandwidth_mbps": bw,
            })
        self.create("flavor", "gn7i", {
            "name": "GPU计算型 gn7i-c8g1.2xlarge", "spec_code": "ecs.gn7i-c8g1.2xlarge",
            "provider": "aliyun", "status": "on_sale", "cpu": 8, "memory_gb": 30,
            "system_disk_gb": 100, "bandwidth_mbps": 10, "gpu": 1,
            "gpu_model": "NVIDIA A10",
        })

    # ------------------------------------------------------------------
    # 基础设施：机房 / 机架 / 物理机 / 虚拟机
    # ------------------------------------------------------------------
    def seed_idc(self):
        idcs = [
            ("hzxx", "杭州西溪数据中心", "HZ-XX", "t4", "杭州",
             "杭州市西湖区文一西路 969 号", "周强", "0571-88012345",
             "自建 T4 级核心机房，承载私有云与大数据平台"),
            ("shwgq", "上海外高桥数据中心", "SH-WGQ", "t3", "上海",
             "上海市浦东新区外高桥保税区华京路 8 号", "吴敏", "021-58761234",
             "电信/联通双线接入，承载私有云上海节点"),
            ("bjyz", "北京亦庄数据中心", "BJ-YZ", "t3", "北京",
             "北京市大兴区亦庄经济开发区科创十四街 99 号", "郑浩", "010-67812345",
             "灾备与北方业务接入机房"),
        ]
        for key, name, code, level, city, addr, contact, phone, desc in idcs:
            self.create("idc", key, {
                "name": name, "code": code, "level": level, "status": "in_use",
                "city": city, "address": addr, "contact": contact, "phone": phone,
                "rack_count": 4, "description": desc,
                "region": self.get("region", "prv").id,
            })

        # 每个机房 4 个机架
        used_u = {"A01": 22, "A02": 26, "A03": 18, "A04": 30}
        for idc_key, prefix in (("hzxx", "HZ-XX"), ("shwgq", "SH-WGQ"),
                                ("bjyz", "BJ-YZ")):
            for code in ("A01", "A02", "A03", "A04"):
                self.create("rack", f"{idc_key}-{code}", {
                    "name": f"{prefix}-{code}", "code": code,
                    "idc": self.get("idc", idc_key).id,
                    "status": "in_use", "total_u": 42, "used_u": used_u[code],
                })
            for code in ("A01", "A02", "A03", "A04"):
                self.link("contain",
                          self.get("idc", idc_key),
                          self.get("rack", f"{idc_key}-{code}"))

        # 物理机：每机房 6 台（4 KVM 宿主机 + 2 大数据裸金属）
        hw_pool = [
            ("浪潮", "NF5280M6", "2x Intel Xeon Gold 6348", 56, 512, 3840,
             "INSPUR", "2022-06-18", "2025-06-17"),
            ("戴尔", "PowerEdge R750", "2x Intel Xeon Platinum 8362", 64, 512, 7680,
             "DELL", "2023-03-05", "2026-03-04"),
            ("华为", "FusionServer 2288H V6", "2x Intel Xeon Gold 6338", 64, 256, 3840,
             "HW", "2022-11-22", "2025-11-21"),
        ]
        pm_specs = []
        for idc_key, city, seg in (("hzxx", "hz", "10"), ("shwgq", "sh", "20"),
                                   ("bjyz", "bj", "30")):
            for i in range(1, 5):
                pm_specs.append((idc_key, f"pm-{city}-kvm-0{i}", seg, 10 + i,
                                 "kvm", i - 1))
            for i in range(1, 3):
                pm_specs.append((idc_key, f"pm-{city}-data-0{i}", seg, 20 + i,
                                 "data", (2 + i) % 4))
        for idx, (idc_key, name, seg, last, role, rack_idx) in enumerate(pm_specs):
            mfr, model_no, cpu_model, cpu, mem, disk, sn_prefix, purchase, warranty = \
                hw_pool[idx % 3]
            if role == "data":
                disk, mem = 15360, 512
            rack_key = f"{idc_key}-A0{rack_idx + 1}"
            sn = (f"{sn_prefix}{purchase[2:4]}{purchase[5:7]}A{idx:04d}"
                  if sn_prefix != "DELL" else
                  f"{7 - idx % 7}XKZ{idx}R{(idx * 3) % 10}")
            self.create("physical_machine", name,
                        self.add_conn_fields("physical_machine", {
                "name": name, "hostname": f"{name}.idc.example.com",
                "sn": sn, "ip": f"192.168.{seg}.{last}",
                "os": "CentOS Linux 7.9", "status": "online",
                "idc": self.get("idc", idc_key).id,
                "rack": self.get("rack", rack_key).id,
                "rack_u": (idx * 2) % 40 + 1,
                "manufacturer": mfr, "model_no": model_no,
                "cpu_model": cpu_model, "cpu": cpu, "memory_gb": mem,
                "disk_gb": disk, "purchase_date": purchase,
                "warranty_expire": warranty,
                "remark": "KVM 虚拟化宿主机" if role == "kvm" else "大数据裸金属节点",
            }, ssh_port=22, ssh_user="opsadmin", ssh_auth_type="password",
                ssh_password="Ops@Demo#2024"))
            self.link("belong",
                      self.get("physical_machine", name),
                      self.get("rack", rack_key))

        # 虚拟机：分布在三个机房的 KVM 宿主机上
        vms = [
            ("vm-settle-01", "hzxx", 0, "10.30.1.11", 8, 16, 200,
             "CentOS Linux 7.9", "清结算应用节点"),
            ("vm-settle-02", "bjyz", 0, "10.30.2.11", 8, 16, 200,
             "CentOS Linux 7.9", "清结算应用节点（灾备）"),
            ("vm-auth-01", "hzxx", 1, "10.30.1.21", 4, 8, 100,
             "Ubuntu 22.04 LTS", "统一认证节点"),
            ("vm-auth-02", "shwgq", 1, "10.30.3.21", 4, 8, 100,
             "Ubuntu 22.04 LTS", "统一认证节点"),
            ("vm-monitor-01", "hzxx", 2, "10.30.1.31", 16, 32, 500,
             "Ubuntu 22.04 LTS", "Prometheus / Alertmanager"),
            ("vm-jump-01", "hzxx", 2, "10.30.1.32", 2, 4, 50,
             "CentOS Linux 7.9", "运维跳板机"),
            ("vm-ci-runner-01", "shwgq", 0, "10.30.3.41", 8, 16, 200,
             "Ubuntu 22.04 LTS", "GitLab Runner"),
            ("vm-ci-runner-02", "shwgq", 2, "10.30.3.42", 8, 16, 200,
             "Ubuntu 22.04 LTS", "GitLab Runner"),
            ("vm-logstash-01", "bjyz", 1, "10.30.2.51", 8, 16, 300,
             "CentOS Linux 7.9", "日志采集"),
            ("vm-nginx-01", "hzxx", 3, "10.30.1.61", 4, 8, 100,
             "CentOS Linux 7.9", "内网反向代理"),
            ("vm-nginx-02", "bjyz", 2, "10.30.2.61", 4, 8, 100,
             "CentOS Linux 7.9", "内网反向代理"),
            ("vm-dev-01", "shwgq", 3, "10.30.3.71", 4, 8, 100,
             "Ubuntu 22.04 LTS", "开发联调环境"),
            ("vm-test-01", "shwgq", 3, "10.30.3.72", 4, 8, 100,
             "Ubuntu 22.04 LTS", "自动化测试环境"),
            ("vm-report-01", "bjyz", 3, "10.30.2.81", 8, 32, 300,
             "CentOS Linux 7.9", "报表调度节点"),
            ("vm-backup-01", "hzxx", 3, "10.30.1.91", 4, 8, 1000,
             "CentOS Linux 7.9", "备份存储节点"),
            ("vm-backup-02", "bjyz", 3, "10.30.2.91", 4, 8, 1000,
             "CentOS Linux 7.9", "异地备份存储节点"),
        ]
        for name, idc_key, host_idx, ip, cpu, mem, disk, os_, remark in vms:
            city = idc_key.split("xx")[0] if idc_key == "hzxx" else \
                ("sh" if idc_key == "shwgq" else "bj")
            host_name = f"pm-{city}-kvm-0{host_idx + 1}"
            self.create("vm", name, self.add_conn_fields("vm", {
                "name": name, "hostname": f"{name}.vm.example.com", "ip": ip,
                "os": os_, "status": "running", "cpu": cpu, "memory_gb": mem,
                "disk_gb": disk, "host": self.get("physical_machine", host_name).id,
                "create_date": "2024-03-12", "expire_date": "2027-03-11",
                "remark": remark,
            }, ssh_port=22, ssh_user="opsadmin", ssh_auth_type="password",
                ssh_password="Ops@Demo#2024"))
            self.link("run",
                      self.get("vm", name),
                      self.get("physical_machine", host_name))

    # ------------------------------------------------------------------
    # 云网络：VPC / 子网 / 安全组 / 负载均衡
    # ------------------------------------------------------------------
    def seed_network(self):
        vpcs = [
            ("hz", "vpc-prod-hangzhou", "vpc-bp1g6x0q1a2b3c4d5e", "aliyun", "hz",
             "172.16.0.0/16", "杭州生产主 VPC，承载电商中台与中间件"),
            ("bj", "vpc-prod-beijing", "vpc-bp2h7y1r2b3c4d5e6f", "aliyun", "bj",
             "172.24.0.0/16", "北京生产 VPC，承载支付与风控业务"),
            ("sh", "vpc-prod-shanghai", "vpc-sh0t1c2p3d4e5f6g7h", "tencent", "sh",
             "10.20.0.0/16", "腾讯云上海生产 VPC"),
            ("hw", "vpc-bigdata-huawei", "vpc-hw1b2c3d4e5f6g7h8i", "huawei", "hw",
             "192.168.0.0/16", "华为云大数据离线计算 VPC"),
        ]
        for key, name, vpc_id, provider, region, cidr, desc in vpcs:
            self.create("vpc", key, {
                "name": name, "vpc_id": vpc_id, "provider": provider,
                "region": self.get("region", region).id, "is_default": False,
                "cidr": cidr, "status": "available", "subnet_count": 2,
                "route_table_count": 2, "description": desc,
            })

        subnets = [
            ("hz-app", "vsw-hz-prod-app-h", "vsw-bp1app0hz0001", "hz",
             "cn-hangzhou-h", "172.16.1.0/24", "172.16.1.253", 198, "应用网段"),
            ("hz-data", "vsw-hz-prod-data-i", "vsw-bp1data0hz002", "hz",
             "cn-hangzhou-i", "172.16.2.0/24", "172.16.2.253", 190, "中间件与数据网段"),
            ("bj-app", "vsw-bj-prod-app-k", "vsw-bp2app0bj0003", "bj",
             "cn-beijing-k", "172.24.1.0/24", "172.24.1.253", 210, "应用网段"),
            ("bj-data", "vsw-bj-prod-data-l", "vsw-bp2data0bj004", "bj",
             "cn-beijing-l", "172.24.2.0/24", "172.24.2.253", 205, "数据网段"),
            ("sh-app2", "subnet-sh-prod-app-2", "subnet-shapp2c5d6e7f8", "sh",
             "ap-shanghai-2", "10.20.1.0/24", "10.20.1.1", 220, "应用网段（可用区2）"),
            ("sh-app3", "subnet-sh-prod-app-3", "subnet-shapp3d6e7f8g9", "sh",
             "ap-shanghai-3", "10.20.2.0/24", "10.20.2.1", 215, "应用网段（可用区3）"),
            ("hw-a", "subnet-hw-data-4a", "subnet-hw4a1b2c3d4e5f", "hw",
             "cn-north-4a", "192.168.1.0/24", "192.168.1.1", 230, "大数据计算网段"),
            ("hw-b", "subnet-hw-data-4b", "subnet-hw4b2c3d4e5f6g", "hw",
             "cn-north-4b", "192.168.2.0/24", "192.168.2.1", 225, "大数据存储网段"),
        ]
        for key, name, sid, vpc, zone, cidr, gw, avail, desc in subnets:
            self.create("subnet", key, {
                "name": name, "subnet_id": sid, "vpc": self.get("vpc", vpc).id,
                "zone": zone, "cidr": cidr, "gateway": gw,
                "status": "available", "available_ip_count": avail,
                "description": desc,
            })
            self.link("contain", self.get("vpc", vpc), self.get("subnet", key))

        sgs = [
            ("hz-web", "sg-hz-web", "sg-bp1web0hz00001", "aliyun", "hz", "hz",
             "normal", 12, 8, 4, 12, "Web 入口安全组，放行 80/443"),
            ("hz-app", "sg-hz-app", "sg-bp1app0hz00002", "aliyun", "hz", "hz",
             "normal", 16, 10, 6, 18, "应用安全组，仅放行内网调用"),
            ("hz-db", "sg-hz-db", "sg-bp1db00hz00003", "aliyun", "hz", "hz",
             "enterprise", 20, 14, 6, 9, "数据库与中间件安全组，最小授权"),
            ("bj-app", "sg-bj-app", "sg-bp2app0bj00004", "aliyun", "bj", "bj",
             "normal", 14, 9, 5, 10, "支付与风控应用安全组"),
            ("sh-web", "sg-sh-web", "sg-shweb01a2b3c4d", "tencent", "sh", "sh",
             "normal", 10, 7, 3, 8, "商城 Web 安全组"),
            ("hw-data", "sg-hw-data", "sg-hwdata1b2c3d4e", "huawei", "hw", "hw",
             "normal", 18, 12, 6, 15, "大数据集群安全组"),
        ]
        for key, name, sg_id, provider, region, vpc, stype, rules, inb, outb, cnt, desc in sgs:
            self.create("security_group", key, {
                "name": name, "sg_id": sg_id, "provider": provider,
                "region": self.get("region", region).id,
                "vpc": self.get("vpc", vpc).id,
                "type": stype, "rule_count": rules,
                "inbound_rule_count": inb, "outbound_rule_count": outb,
                "instance_count": cnt, "description": desc,
            })
            self.link("contain", self.get("vpc", vpc), self.get("security_group", key))

        slbs = [
            ("mall-gw", "slb-mall-gateway", "alb-mallgw0hz0001", "alb", "aliyun",
             "hz", "hz", "mall-gw.cn-hangzhou.alb.aliyuncs.com", "internet",
             "443: HTTPS（证书 *.example.com）-> 后端组 k8s-ingress:30443\n"
             "80: HTTP -> 重定向至 443", "subscription", "2027-03-31 23:59:59",
             "电商主站入口 ALB"),
            ("pay-nlb", "slb-pay-nlb", "nlb-pay0bj000002", "nlb", "aliyun",
             "bj", "bj", "pay-nlb.internal.example.com", "intranet",
             "8443: TCP -> 支付网关服务组", "subscription", "2026-12-31 23:59:59",
             "支付网关内网 NLB"),
            ("shop-clb", "slb-shop-clb", "lb-shop0sh00003", "clb", "tencent",
             "sh", "sh", "shop-gw-01.clb.tencentclb.com", "internet",
             "443: HTTPS -> 商城后端组\n80: HTTP -> 重定向 443",
             "pay_as_you_go", None, "小程序商城入口 CLB"),
            ("bi-api", "slb-bigdata-api", "alb-bi0hw000004", "alb", "huawei",
             "hw", "hw", "bi-api.bigdata.internal", "intranet",
             "8080: HTTP -> 暂无后端服务器组（新建，待挂载）",
             "pay_as_you_go", None, "数据服务 API 入口"),
        ]
        for key, name, lb_id, ltype, provider, region, vpc, addr, ntype, \
                listeners, charge, expire, desc in slbs:
            data = {
                "name": name, "lb_id": lb_id, "type": ltype, "provider": provider,
                "region": self.get("region", region).id,
                "vpc": self.get("vpc", vpc).id,
                "status": "running", "address": addr, "network_type": ntype,
                "listeners": listeners, "charge_type": charge, "description": desc,
            }
            if expire:
                data["expire_time"] = expire
            self.create("slb", key, data)
            self.link("contain", self.get("vpc", vpc), self.get("slb", key))

    # ------------------------------------------------------------------
    # 云主机
    # ------------------------------------------------------------------
    def seed_cloud_vm(self):
        vms = []
        # k8s 杭州集群：3 master + 5 worker
        for i in range(1, 4):
            vms.append(dict(
                key=f"khz-m{i}", name=f"prod-k8s-hz-master-0{i}",
                iid=f"i-bp1k8smaster{i:04d}", provider="aliyun", region="hz",
                zone="cn-hangzhou-h", project="mall", flavor="g7x", owner="陈杰",
                sys=100, data=0, ip=f"172.16.1.{10 + i}",
                vpc="vpc-prod-hangzhou", subnet="vsw-hz-prod-app-h",
                sg="sg-hz-app", image="Alibaba Cloud Linux 3.2104 LTS 64位",
                ctime="2024-04-10 10:2%d:00" % i, remark="k8s-prod-hangzhou master",
            ))
        for i in range(1, 6):
            vms.append(dict(
                key=f"khz-n{i}", name=f"prod-k8s-hz-node-0{i}",
                iid=f"i-bp1k8snode{i:05d}", provider="aliyun", region="hz",
                zone="cn-hangzhou-h" if i % 2 else "cn-hangzhou-i",
                project="mall", flavor="g72x", owner="陈杰",
                sys=100, data=500, ip=f"172.16.1.{30 + i}",
                vpc="vpc-prod-hangzhou",
                subnet="vsw-hz-prod-app-h" if i % 2 else "vsw-hz-prod-data-i",
                sg="sg-hz-app", image="Alibaba Cloud Linux 3.2104 LTS 64位",
                ctime="2024-04-10 11:%02d:00" % i, remark="k8s-prod-hangzhou worker",
                pub=("120.55.96.%d" % (20 + i)) if i <= 2 else None,
            ))
        # k8s 上海集群：3 master + 3 worker
        for i in range(1, 4):
            vms.append(dict(
                key=f"ksh-m{i}", name=f"prod-k8s-sh-master-0{i}",
                iid=f"ins-shk8smaster{i:03d}", provider="tencent", region="sh",
                zone="ap-shanghai-2", project="mall", flavor="s62x", owner="陈杰",
                sys=100, data=0, ip=f"10.20.1.{10 + i}",
                vpc="vpc-prod-shanghai", subnet="subnet-sh-prod-app-2",
                sg="sg-sh-web", image="TencentOS Server 3.2 (TK4)",
                ctime="2024-06-18 09:1%d:00" % i, remark="k8s-prod-shanghai master",
            ))
        for i in range(1, 4):
            vms.append(dict(
                key=f"ksh-n{i}", name=f"prod-k8s-sh-node-0{i}",
                iid=f"ins-shk8snode{i:04d}", provider="tencent", region="sh",
                zone="ap-shanghai-3", project="mall", flavor="s62x", owner="陈杰",
                sys=100, data=300, ip=f"10.20.2.{30 + i}",
                vpc="vpc-prod-shanghai", subnet="subnet-sh-prod-app-3",
                sg="sg-sh-web", image="TencentOS Server 3.2 (TK4)",
                ctime="2024-06-18 09:3%d:00" % i, remark="k8s-prod-shanghai worker",
            ))
        # 测试集群（私有云）
        for i in range(1, 4):
            vms.append(dict(
                key=f"kt-n{i}", name=f"test-k8s-node-0{i}",
                iid=f"prv-k8stest{i:06d}", provider="private", region="prv",
                zone="idc-hz-xx", project="ops", flavor="g72x", owner="陈杰",
                sys=100, data=200, ip=f"10.30.1.{110 + i}",
                vpc="私有云资源池", subnet="private-subnet-01",
                sg="private-default", image="Ubuntu 22.04 LTS",
                ctime="2024-09-02 15:0%d:00" % i, remark="k8s-test 节点",
            ))
        # 业务独立云主机
        vms += [
            dict(key="pay1", name="prod-pay-gateway-01", iid="i-bp2paygw00001a",
                 provider="aliyun", region="bj", zone="cn-beijing-k",
                 project="pay", flavor="c74x", owner="王芳", sys=100, data=500,
                 ip="172.24.1.11", vpc="vpc-prod-beijing", subnet="vsw-bj-prod-app-k",
                 sg="sg-bj-app", image="Alibaba Cloud Linux 3.2104 LTS 64位",
                 ctime="2024-05-20 14:30:00", remark="支付网关独占物理规格"),
            dict(key="pay2", name="prod-pay-gateway-02", iid="i-bp2paygw00002b",
                 provider="aliyun", region="bj", zone="cn-beijing-l",
                 project="pay", flavor="c74x", owner="王芳", sys=100, data=500,
                 ip="172.24.2.11", vpc="vpc-prod-beijing", subnet="vsw-bj-prod-data-l",
                 sg="sg-bj-app", image="Alibaba Cloud Linux 3.2104 LTS 64位",
                 ctime="2024-05-20 14:35:00", remark="支付网关独占物理规格"),
            dict(key="risk1", name="prod-risk-01", iid="i-bp2risk000003c",
                 provider="aliyun", region="bj", zone="cn-beijing-k",
                 project="pay", flavor="g72x", owner="赵磊", sys=100, data=200,
                 ip="172.24.1.21", vpc="vpc-prod-beijing", subnet="vsw-bj-prod-app-k",
                 sg="sg-bj-app", image="Alibaba Cloud Linux 3.2104 LTS 64位",
                 ctime="2024-07-08 10:00:00", remark="风控实时计算节点"),
            dict(key="risk2", name="prod-risk-02", iid="i-bp2risk000004d",
                 provider="aliyun", region="bj", zone="cn-beijing-k",
                 project="pay", flavor="gn7i", owner="赵磊", sys=100, data=500,
                 ip="172.24.1.22", vpc="vpc-prod-beijing", subnet="vsw-bj-prod-app-k",
                 sg="sg-bj-app", image="Alibaba Cloud Linux 3.2104 LTS 64位",
                 ctime="2025-01-15 16:40:00", remark="风控模型推理 GPU 节点"),
            dict(key="opsmon", name="prod-ops-agent-01", iid="i-bp1ops0000005e",
                 provider="aliyun", region="hz", zone="cn-hangzhou-h",
                 project="ops", flavor="g7x", owner="陈杰", sys=100, data=200,
                 ip="172.16.1.99", vpc="vpc-prod-hangzhou",
                 subnet="vsw-hz-prod-app-h", sg="sg-hz-app",
                 image="Alibaba Cloud Linux 3.2104 LTS 64位",
                 ctime="2024-03-01 09:00:00", remark="监控采集与告警通知节点"),
        ]
        for v in vms:
            data = {
                "name": v["name"], "instance_id": v["iid"], "status": "running",
                "os": v["image"].split(" (")[0], "provider": v["provider"],
                "region": self.get("region", v["region"]).id, "zone": v["zone"],
                "project": self.get("project", v["project"]).id,
                "flavor": self.get("flavor", v["flavor"]).id,
                "owner": v["owner"], "system_disk_gb": v["sys"],
                "data_disk_gb": v["data"] or None,
                "private_ip": v["ip"], "vpc": v["vpc"], "subnet": v["subnet"],
                "security_group": v["sg"], "image": v["image"],
                "create_time": v["ctime"], "expire_time": "2027-04-30 23:59:59",
                "remark": v["remark"],
            }
            if v.get("pub"):
                data["public_ip"] = v["pub"]
            self.create("cloud_vm", v["key"],
                        self.add_conn_fields(
                            "cloud_vm", data, ssh_port=22, ssh_user="opsadmin",
                            ssh_auth_type="password",
                            ssh_password="Ops@Demo#2024"))
            self.link("belong",
                      self.get("cloud_vm", v["key"]),
                      self.get("region", v["region"]))

    # ------------------------------------------------------------------
    # 容器平台：K8s 集群 / 镜像仓库
    # ------------------------------------------------------------------
    def seed_k8s(self):
        clusters = [
            ("hz", "k8s-prod-hangzhou", "v1.28.3", "cloud", "aliyun", "calico",
             "10.244.0.0/16", "10.96.0.0/12",
             "https://api.k8s-prod-hz.example.com:6443", 3, 5,
             "杭州生产集群，承载电商中台与用户中心核心服务"),
            ("sh", "k8s-prod-shanghai", "v1.28.3", "cloud", "tencent", "calico",
             "10.245.0.0/16", "10.97.0.0/12",
             "https://api.k8s-prod-sh.example.com:6443", 3, 3,
             "上海生产集群，承载小程序商城与边缘接入服务"),
            ("test", "k8s-test", "v1.27.6", "self", "private", "flannel",
             "172.20.0.0/16", "172.21.0.0/16",
             "https://api.k8s-test.example.com:6443", 3, 3,
             "测试与预发集群，基于私有云自建"),
        ]
        for key, name, version, mode, provider, plugin, pod_cidr, svc_cidr, \
                api, masters, nodes, desc in clusters:
            self.create("k8s_cluster", key,
                        self.add_conn_fields("k8s_cluster", {
                "name": name, "version": version, "deploy_mode": mode,
                "provider": provider, "status": "running",
                "network_plugin": plugin, "pod_cidr": pod_cidr,
                "service_cidr": svc_cidr, "api_server": api,
                "master_count": masters, "node_count": nodes,
                "description": desc,
            }, tls_skip_verify=(key == "test")))

        # 集群 -> 节点（云主机）
        node_map = {
            "hz": [f"khz-m{i}" for i in range(1, 4)] +
                  [f"khz-n{i}" for i in range(1, 6)],
            "sh": [f"ksh-m{i}" for i in range(1, 4)] +
                  [f"ksh-n{i}" for i in range(1, 4)],
            "test": [f"kt-n{i}" for i in range(1, 4)],
        }
        for cluster_key, node_keys in node_map.items():
            for nk in node_keys:
                self.link("run",
                          self.get("k8s_cluster", cluster_key),
                          self.get("cloud_vm", nk))

        registries = [
            ("harbor", "harbor-prod", "harbor", "https://harbor.example.com",
             "basic", "robot$ci-cd", "Harbor@Robot#2024", 18, 1240,
             "自建 Harbor 主仓库，全集群镜像分发"),
            ("acr", "acr-hangzhou", "acr", "https://registry.cn-hangzhou.aliyuncs.com",
             "token", "ci@example", "acr-token-9f2c7a", 25, 860,
             "阿里云容器镜像服务企业版，用于杭州集群就近拉取"),
        ]
        for key, name, rtype, url, auth, user, pwd, proj_cnt, img_cnt, desc in registries:
            self.create("image_registry", key, {
                "name": name, "type": rtype, "url": url, "status": "normal",
                "auth_type": auth, "username": user, "password": pwd,
                "project_count": proj_cnt, "image_count": img_cnt,
                "description": desc,
            })

        for cluster_key in ("hz", "sh", "test"):
            self.link("connect",
                      self.get("k8s_cluster", cluster_key),
                      self.get("image_registry", "harbor"))
        self.link("connect",
                  self.get("k8s_cluster", "hz"),
                  self.get("image_registry", "acr"))

    # ------------------------------------------------------------------
    # 中间件
    # ------------------------------------------------------------------
    def seed_middleware(self):
        mysqls = [
            ("mall", "mysql-mall-prod", "8.0.36", "master_slave", "prod",
             "mysql-mall-prod.rds.aliyuncs.com", 3306, 2000, 2, "mall", "马超",
             "电商中台订单/商品库",
             [("mysql-mall-01", "172.16.2.11", "master"),
              ("mysql-mall-02", "172.16.2.12", "slave")]),
            ("pay", "mysql-pay-prod", "8.0.36", "mgr", "prod",
             "mysql-pay-prod.rds.aliyuncs.com", 3306, 3000, 3, "pay", "冯雪",
             "支付核心账务库，MGR 三节点",
             [("mysql-pay-01", "172.24.2.11", "primary"),
              ("mysql-pay-02", "172.24.2.12", "secondary"),
              ("mysql-pay-03", "172.24.2.13", "secondary")]),
            ("user", "mysql-user-prod", "8.0.32", "master_slave", "prod",
             "mysql-user-prod.rds.aliyuncs.com", 3306, 1000, 2, "user", "何斌",
             "用户中心账号库",
             [("mysql-user-01", "172.16.2.21", "master"),
              ("mysql-user-02", "172.16.2.22", "slave")]),
            ("dw", "mysql-dw-prod", "8.0.36", "master_slave", "prod",
             "mysql-dw-prod.rds.aliyuncs.com", 3306, 4000, 2, "data", "邓超",
             "数仓 ODS 层与报表库",
             [("mysql-dw-01", "192.168.1.11", "master"),
              ("mysql-dw-02", "192.168.1.12", "slave")]),
        ]
        for key, name, ver, mode, env, addr, port, storage, cnt, proj, owner, \
                desc, nodes in mysqls:
            self.create("mysql_cluster", key, {
                "name": name, "version": ver, "mode": mode, "env": env,
                "status": "running", "address": addr, "port": port,
                "admin_account": "dba_admin", "admin_password": "Dba@Mysql#2025",
                "storage_gb": storage, "node_count": cnt,
                "nodes": [{"name": n, "ip": ip, "role": r} for n, ip, r in nodes],
                "project": self.get("project", proj).id, "owner": owner,
                "description": desc,
            })

        redises = [
            ("mall", "redis-mall-prod", "7.2.4", "cluster", "prod",
             "redis-mall-prod.redis.aliyuncs.com", 6379, 256, 6, "mall", "马超",
             "电商缓存集群，3 主 3 从",
             [("redis-mall-0%d" % i, "172.16.2.3%d" % i,
               "master" if i <= 3 else "replica") for i in range(1, 7)]),
            ("pay", "redis-pay-prod", "7.0.15", "sentinel", "prod",
             "redis-pay-prod.redis.aliyuncs.com", 26379, 128, 5, "pay", "冯雪",
             "支付热点数据与分布式锁，哨兵模式",
             [("redis-pay-01", "172.24.2.21", "master"),
              ("redis-pay-02", "172.24.2.22", "replica"),
              ("redis-pay-sentinel-01", "172.24.2.23", "sentinel"),
              ("redis-pay-sentinel-02", "172.24.2.24", "sentinel"),
              ("redis-pay-sentinel-03", "172.24.2.25", "sentinel")]),
            ("user", "redis-user-prod", "6.2.14", "sentinel", "prod",
             "redis-user-prod.redis.aliyuncs.com", 26379, 64, 5, "user", "何斌",
             "会话与验证码缓存",
             [("redis-user-01", "172.16.2.41", "master"),
              ("redis-user-02", "172.16.2.42", "replica"),
              ("redis-user-sentinel-01", "172.16.2.43", "sentinel"),
              ("redis-user-sentinel-02", "172.16.2.44", "sentinel"),
              ("redis-user-sentinel-03", "172.16.2.45", "sentinel")]),
            ("risk", "redis-risk-prod", "7.2.4", "cluster", "prod",
             "redis-risk-prod.redis.aliyuncs.com", 6379, 192, 6, "pay", "赵磊",
             "风控特征缓存集群，3 主 3 从",
             [("redis-risk-0%d" % i, "172.24.2.3%d" % i,
               "master" if i <= 3 else "replica") for i in range(1, 7)]),
        ]
        for key, name, ver, mode, env, addr, port, mem, cnt, proj, owner, \
                desc, nodes in redises:
            self.create("redis_cluster", key, {
                "name": name, "version": ver, "mode": mode, "env": env,
                "status": "running", "address": addr, "port": port,
                "password": "Redis@Cluster#2025", "max_memory_gb": mem,
                "node_count": cnt,
                "nodes": [{"name": n, "ip": ip, "role": r} for n, ip, r in nodes],
                "project": self.get("project", proj).id, "owner": owner,
                "description": desc,
            })

        mongos = [
            ("user", "mongo-user-prod", "6.0.14", "replica_set", "prod",
             "mongo-user-prod.mongodb.example.com", 27017, 800, 3, None, "user",
             "何斌", "用户画像与行为数据副本集",
             [("mongo-user-01", "172.16.2.51", "primary"),
              ("mongo-user-02", "172.16.2.52", "secondary"),
              ("mongo-user-03", "172.16.2.53", "arbiter")]),
            ("risk", "mongo-risk-prod", "7.0.5", "sharded", "prod",
             "mongo-risk-prod.mongodb.example.com", 27017, 6000, 11, 3, "pay",
             "赵磊", "风控事件库，3 分片集群",
             [("mongo-risk-mongos-01", "172.24.2.41", "mongos"),
              ("mongo-risk-mongos-02", "172.24.2.42", "mongos"),
              ("mongo-risk-cfg-01", "172.24.2.43", "config"),
              ("mongo-risk-cfg-02", "172.24.2.44", "config"),
              ("mongo-risk-cfg-03", "172.24.2.45", "config"),
              ("mongo-risk-s1-01", "172.24.2.46", "shard1"),
              ("mongo-risk-s1-02", "172.24.2.47", "shard1"),
              ("mongo-risk-s2-01", "172.24.2.48", "shard2"),
              ("mongo-risk-s2-02", "172.24.2.49", "shard2"),
              ("mongo-risk-s3-01", "172.24.2.50", "shard3"),
              ("mongo-risk-s3-02", "172.24.2.51", "shard3")]),
        ]
        for key, name, ver, mode, env, addr, port, storage, cnt, shards, proj, \
                owner, desc, nodes in mongos:
            data = {
                "name": name, "version": ver, "mode": mode, "env": env,
                "status": "running", "address": addr, "port": port,
                "admin_account": "mongo_admin", "admin_password": "Mongo@Admin#2025",
                "storage_gb": storage, "node_count": cnt,
                "nodes": [{"name": n, "ip": ip, "role": r} for n, ip, r in nodes],
                "project": self.get("project", proj).id, "owner": owner,
                "description": desc,
            }
            if shards:
                data["shard_count"] = shards
            self.create("mongodb_cluster", key, data)

        kafkas = [
            ("main", "kafka-main-prod", "3.6.1", "prod",
             "kafka-01.example.com:9093,kafka-02.example.com:9093,"
             "kafka-03.example.com:9093", True, "scram_sha_256", 5, 48, 320, 168,
             "mall", "马超", "业务消息主集群（订单、支付、风控事件）",
             [("kafka-0%d" % i, "172.16.2.6%d" % i) for i in range(1, 6)]),
            ("log", "kafka-log-prod", "3.5.2", "prod",
             "kafka-log-01.example.com:9092,kafka-log-02.example.com:9092,"
             "kafka-log-03.example.com:9092", False, None, 3, 12, 96, 72,
             "ops", "陈杰", "日志与监控数据通道",
             [("kafka-log-0%d" % i, "172.16.2.7%d" % i) for i in range(1, 4)]),
        ]
        for key, name, ver, env, servers, sasl, mech, brokers, topics, parts, \
                retention, proj, owner, desc, nodes in kafkas:
            self.create("kafka_cluster", key, {
                "name": name, "version": ver, "env": env, "status": "running",
                "bootstrap_servers": servers, "sasl": sasl,
                "sasl_mechanism": mech, "username": "kafka_client" if sasl else None,
                "password": "Kafka@Sasl#2025" if sasl else None,
                "broker_count": brokers, "topic_count": topics,
                "partition_count": parts, "retention_hours": retention,
                "nodes": [{"name": n, "ip": ip, "role": "broker"}
                          for n, ip in nodes],
                "project": self.get("project", proj).id, "owner": owner,
                "description": desc,
            })

        rabbits = [
            ("trade", "rabbitmq-trade-prod", "3.12.12", "prod",
             "rmq-trade-01.example.com", 5672,
             "http://rmq-trade-mgmt.example.com:15672", "/trade", 3, 86,
             "mall", "马超", "交易链路消息（订单状态机、库存扣减）",
             [("rmq-trade-0%d" % i, "172.16.2.8%d" % i) for i in range(1, 4)]),
            ("notify", "rabbitmq-notify-prod", "3.11.25", "prod",
             "rmq-notify-01.example.com", 5672,
             "http://rmq-notify-mgmt.example.com:15672", "/notify", 3, 34,
             "user", "何斌", "短信/邮件/站内信通知消息",
             [("rmq-notify-0%d" % i, "172.16.2.9%d" % i) for i in range(1, 4)]),
        ]
        for key, name, ver, env, addr, port, mgmt, vhost, cnt, queues, proj, \
                owner, desc, nodes in rabbits:
            self.create("rabbitmq_cluster", key, {
                "name": name, "version": ver, "env": env, "status": "running",
                "address": addr, "port": port, "management_url": mgmt,
                "username": "rmq_admin", "password": "Rabbit@Mq#2025",
                "virtual_host": vhost, "node_count": cnt, "queue_count": queues,
                "nodes": [{"name": n, "ip": ip, "role": "disc"}
                          for n, ip in nodes],
                "project": self.get("project", proj).id, "owner": owner,
                "description": desc,
            })

        ess = [
            ("search", "es-search-prod", "8.11.3", "green",
             "https://es-search.example.com:9200", 9200, 6, 180, 65, 4800,
             "mall", "吴磊", "商品搜索与订单查询集群",
             [("es-search-master-0%d" % i, "172.16.2.10%d" % i, "master")
              for i in range(1, 4)] +
             [("es-search-data-0%d" % i, "172.16.2.11%d" % i, "data_hot")
              for i in range(1, 4)]),
            ("monitor", "es-monitor-prod", "8.9.2", "green",
             "https://es-monitor.example.com:9200", 9200, 3, 240, 120, 2400,
             "ops", "陈杰", "日志与监控指标存储集群",
             [("es-monitor-0%d" % i, "172.16.2.12%d" % i, "master,data")
              for i in range(1, 4)]),
        ]
        for key, name, ver, status, addr, port, cnt, shards, indices, storage, \
                proj, owner, desc, nodes in ess:
            self.create("elasticsearch_cluster", key, {
                "name": name, "version": ver, "env": "prod", "status": status,
                "address": addr, "port": port, "username": "elastic",
                "password": "Elastic@Search#2025", "node_count": cnt,
                "shard_count": shards, "index_count": indices,
                "storage_gb": storage,
                "nodes": [{"name": n, "ip": ip, "role": r} for n, ip, r in nodes],
                "project": self.get("project", proj).id, "owner": owner,
                "description": desc,
            })

    # ------------------------------------------------------------------
    # 业务系统及其关系
    # ------------------------------------------------------------------
    def seed_system(self):
        systems = [
            ("order", "订单中心", "core", "张伟", "https://order.example.com",
             "mall", "订单全生命周期管理，日均单量约 120 万"),
            ("goods", "商品中心", "important", "周婷", "https://goods.example.com",
             "mall", "商品、类目、库存与价格管理"),
            ("search", "搜索服务", "important", "吴磊", "https://search.example.com",
             "mall", "商品搜索与站内检索服务"),
            ("paygw", "支付网关", "core", "王芳", "https://paygw.example.com",
             "pay", "统一收单、路由与渠道对接"),
            ("settle", "清结算系统", "important", "孙倩", None,
             "pay", "商户清分、结算与对账"),
            ("risk", "风控引擎", "core", "赵磊", "https://risk.example.com",
             "pay", "实时交易风控与规则引擎"),
            ("ucenter", "用户中心", "core", "李娜", "https://user.example.com",
             "user", "统一账号、会员与权益体系"),
            ("sso", "统一认证平台", "important", "朱军", "https://sso.example.com",
             "user", "OAuth2 单点登录与令牌服务"),
            ("monitor", "监控告警平台", "important", "陈杰",
             "https://monitor.example.com", "ops",
             "Prometheus + Grafana + 告警值班"),
            ("dw", "数据仓库", "important", "刘洋", None,
             "data", "离线数仓（Hive/Spark）与实时数仓（Flink）"),
        ]
        for key, name, level, owner, url, proj, desc in systems:
            data = {
                "name": name, "level": level, "status": "running",
                "owner": owner, "description": desc,
            }
            if url:
                data["url"] = url
            self.create("system", key, data)
            self.link("contain",
                      self.get("project", proj), self.get("system", key))

        g = self.get
        # 系统运行于哪些资源
        for s in ("order", "goods", "search", "ucenter"):
            self.link("run", g("system", s), g("k8s_cluster", "hz"))
        self.link("run", g("system", "paygw"), g("cloud_vm", "pay1"))
        self.link("run", g("system", "paygw"), g("cloud_vm", "pay2"))
        self.link("run", g("system", "risk"), g("cloud_vm", "risk1"))
        self.link("run", g("system", "risk"), g("cloud_vm", "risk2"))
        self.link("run", g("system", "settle"), g("vm", "vm-settle-01"))
        self.link("run", g("system", "settle"), g("vm", "vm-settle-02"))
        self.link("run", g("system", "sso"), g("vm", "vm-auth-01"))
        self.link("run", g("system", "sso"), g("vm", "vm-auth-02"))
        self.link("run", g("system", "monitor"), g("vm", "vm-monitor-01"))
        self.link("run", g("system", "monitor"), g("cloud_vm", "opsmon"))
        for i in (1, 2):
            for city in ("hz", "sh", "bj"):
                self.link("run", g("system", "dw"),
                          g("physical_machine", f"pm-{city}-data-0{i}"))

        # 系统连接中间件
        connects = {
            "order": [("mysql_cluster", "mall"), ("redis_cluster", "mall"),
                      ("rabbitmq_cluster", "trade"),
                      ("elasticsearch_cluster", "search")],
            "goods": [("mysql_cluster", "mall"), ("redis_cluster", "mall"),
                      ("elasticsearch_cluster", "search")],
            "search": [("elasticsearch_cluster", "search"),
                       ("kafka_cluster", "main"), ("redis_cluster", "mall")],
            "paygw": [("mysql_cluster", "pay"), ("redis_cluster", "pay"),
                      ("kafka_cluster", "main"), ("rabbitmq_cluster", "trade")],
            "settle": [("mysql_cluster", "pay"), ("kafka_cluster", "main")],
            "risk": [("redis_cluster", "risk"), ("kafka_cluster", "main"),
                     ("mongodb_cluster", "risk")],
            "ucenter": [("mysql_cluster", "user"), ("redis_cluster", "user"),
                        ("mongodb_cluster", "user")],
            "sso": [("mysql_cluster", "user"), ("redis_cluster", "user")],
            "monitor": [("kafka_cluster", "log"),
                        ("elasticsearch_cluster", "monitor")],
            "dw": [("mysql_cluster", "dw"), ("kafka_cluster", "main")],
        }
        for s, targets in connects.items():
            for model_code, key in targets:
                self.link("connect", g("system", s), g(model_code, key))

        # 负载均衡 -> 后端云主机
        for nk in ("khz-n1", "khz-n2"):
            self.link("connect", g("slb", "mall-gw"), g("cloud_vm", nk))
        for pk in ("pay1", "pay2"):
            self.link("connect", g("slb", "pay-nlb"), g("cloud_vm", pk))
        for nk in ("ksh-n1", "ksh-n2", "ksh-n3"):
            self.link("connect", g("slb", "shop-clb"), g("cloud_vm", nk))

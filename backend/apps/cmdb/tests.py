from rest_framework.test import APITestCase

from apps.cmdb.models import (
    AssetInstance,
    AssetModel,
    FieldPermission,
    ModelPermission,
    ModelSubscription,
)
from apps.users.models import Role, User


class CmdbApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="admin", password="admin123", nickname="管理员"
        )
        cls.ops_role = Role.objects.create(code="ops", name="运维")
        cls.user = User.objects.create_user(username="alice", password="pass1234")
        cls.user.roles.add(cls.ops_role)

        cls.vm = AssetModel.objects.create(code="vm", name="虚拟机")
        cls.pm = AssetModel.objects.create(code="pm", name="物理机")
        cls.pm.fields.create(code="name", name="名称", field_type="char",
                             required=True, order=0)
        cls.pm.fields.create(code="ip", name="IP", field_type="char",
                             required=True, order=1)
        cls.vm.fields.create(code="name", name="名称", field_type="char",
                             required=True, order=0)
        cls.vm.fields.create(code="ip", name="IP", field_type="char",
                             required=True, order=1)
        cls.vm.fields.create(code="cpu", name="CPU", field_type="int", order=2)
        cls.vm.fields.create(code="secret", name="机密备注", field_type="char", order=3)

    def login(self, username, password):
        resp = self.client.post("/api/auth/login/",
                                {"username": username, "password": password})
        assert resp.status_code == 200 and resp.data["code"] == 0, resp.data
        token = resp.data["data"]["accessToken"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_login(self):
        resp = self.client.post("/api/auth/login/",
                                {"username": "admin", "password": "admin123"})
        self.assertEqual(resp.data["code"], 0)
        self.assertIn("accessToken", resp.data["data"])

    def test_view_requires_subscription(self):
        self.login("alice", "pass1234")
        resp = self.client.get("/api/cmdb/instances/?model=vm")
        self.assertEqual(resp.status_code, 403)
        self.assertIn("未订阅", resp.data["message"])

        ModelSubscription.objects.create(model=self.vm, role=self.ops_role)
        resp = self.client.get("/api/cmdb/instances/?model=vm")
        self.assertEqual(resp.data["code"], 0)

    def test_create_validation_and_required(self):
        self.login("alice", "pass1234")
        ModelPermission.objects.create(role=self.ops_role, model=self.vm, can_add=True)
        # 缺必填字段
        resp = self.client.post("/api/cmdb/instances/", {"model": "vm", "ip": "10.0.0.1"},
                                format="json")
        self.assertEqual(resp.status_code, 400)
        # 正常创建，int 字段从字符串规整
        resp = self.client.post(
            "/api/cmdb/instances/",
            {"model": "vm", "name": "web-01", "ip": "10.0.0.1", "cpu": "4"},
            format="json",
        )
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data["data"]["cpu"], 4)
        self.assertEqual(resp.data["data"]["display_name"], "web-01")

    def test_field_level_read_permission(self):
        ModelSubscription.objects.create(model=self.vm, role=self.ops_role)
        ModelPermission.objects.create(role=self.ops_role, model=self.vm, can_add=True)
        self.login("alice", "pass1234")
        self.client.post("/api/cmdb/instances/",
                         {"model": "vm", "name": "db-01", "ip": "10.0.0.2",
                          "secret": "root密码"}, format="json")

        resp = self.client.get("/api/cmdb/instances/?model=vm")
        self.assertIn("secret", resp.data["data"]["list"][0])  # 无配置默认可读

        secret = self.vm.fields.get(code="secret")
        FieldPermission.objects.create(role=self.ops_role, field=secret,
                                       can_read=False, can_write=False)
        resp = self.client.get("/api/cmdb/instances/?model=vm")
        self.assertNotIn("secret", resp.data["data"]["list"][0])

        # 无写权限的字段提交被拒
        ModelPermission.objects.filter(role=self.ops_role, model=self.vm) \
            .update(can_change=True)
        inst = AssetInstance.objects.get(model=self.vm)
        resp = self.client.patch(f"/api/cmdb/instances/{inst.id}/",
                                 {"secret": "x"}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("secret", resp.data["data"])

    def test_relations(self):
        from apps.cmdb.models import ModelRelation, ModelRelationBinding

        # 通用关系类型 + 模型关联绑定：vm -run-> pm
        rel = ModelRelation.objects.create(code="run", name="运行于",
                                           inverse_name="运行")
        ModelRelationBinding.objects.create(relation=rel, source_model=self.vm,
                                            target_model=self.pm)
        self.login("admin", "admin123")
        pm = self.client.post("/api/cmdb/instances/",
                              {"model": "pm", "name": "pm-01", "ip": "1.1.1.1"},
                              format="json").data["data"]
        vm = self.client.post("/api/cmdb/instances/",
                              {"model": "vm", "name": "vm-01", "ip": "2.2.2.2"},
                              format="json").data["data"]
        resp = self.client.post(f"/api/cmdb/instances/{vm['id']}/relations/",
                                {"relation": rel.code, "target": pm["id"]}, format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data["data"]["target_display"], "pm-01")
        self.assertEqual(resp.data["data"]["relation_inverse_name"], "运行")

        resp = self.client.get(f"/api/cmdb/instances/{vm['id']}/relations/")
        self.assertEqual(len(resp.data["data"]), 1)

        # 未绑定该关系类型的模型对之间不能创建关系
        vm2 = self.client.post("/api/cmdb/instances/",
                               {"model": "vm", "name": "vm-02", "ip": "2.2.2.3"},
                               format="json").data["data"]
        bad = self.client.post(f"/api/cmdb/instances/{vm['id']}/relations/",
                               {"relation": rel.code, "target": vm2["id"]},
                               format="json")
        self.assertEqual(bad.status_code, 400)
        self.assertIn("未定义", bad.data["message"])

    def test_relation_binding_cardinality(self):
        from apps.cmdb.models import ModelRelation, ModelRelationBinding

        rel = ModelRelation.objects.create(code="run", name="运行于")
        binding = ModelRelationBinding.objects.create(
            relation=rel, source_model=self.vm, target_model=self.pm,
            cardinality="many_to_one",
        )
        self.login("admin", "admin123")
        mk = lambda model, name, ip: self.client.post(
            "/api/cmdb/instances/", {"model": model, "name": name, "ip": ip},
            format="json").data["data"]
        pm1, pm2 = mk("pm", "pm-01", "1.1.1.1"), mk("pm", "pm-02", "1.1.1.2")
        vm1, vm2 = mk("vm", "vm-01", "2.2.2.1"), mk("vm", "vm-02", "2.2.2.2")
        add = lambda vm, pm: self.client.post(
            f"/api/cmdb/instances/{vm['id']}/relations/",
            {"relation": rel.code, "target": pm["id"]}, format="json")

        # N:1 —— 一个源实例只能关联一个目标，多个源可关联同一目标
        self.assertEqual(add(vm1, pm1).status_code, 201)
        resp = add(vm1, pm2)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("多对一", resp.data["message"])
        self.assertEqual(add(vm2, pm1).status_code, 201)

        # 重复添加同一对实例关系返回「已存在」，不触发基数校验
        dup = add(vm1, pm1)
        self.assertEqual(dup.status_code, 200)
        self.assertEqual(dup.data["message"], "已存在")

        # 1:1 —— 目标实例也只能被一个源关联
        binding.cardinality = "one_to_one"
        binding.save()
        vm3 = mk("vm", "vm-03", "2.2.2.4")
        pm3 = mk("pm", "pm-03", "1.1.1.3")
        self.assertEqual(add(vm3, pm3).status_code, 201)
        vm4 = mk("vm", "vm-04", "2.2.2.5")
        resp = add(vm4, pm3)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("一对一", resp.data["message"])

    def test_relation_bindings_model_filter(self):
        from apps.cmdb.models import ModelRelation, ModelRelationBinding

        run = ModelRelation.objects.create(code="run", name="运行于")
        depend = ModelRelation.objects.create(code="depend", name="依赖")
        ModelRelationBinding.objects.create(relation=run, source_model=self.vm,
                                            target_model=self.pm)
        ModelRelationBinding.objects.create(relation=depend, source_model=self.pm,
                                            target_model=self.pm)
        self.login("admin", "admin123")
        resp = self.client.get(f"/api/cmdb/relation-bindings/?model={self.vm.id}")
        pairs = {(r["relation_code"], r["source_model_code"],
                  r["target_model_code"]) for r in resp.data}
        self.assertEqual(pairs, {("run", "vm", "pm")})

    def test_superuser_bypasses_subscription(self):
        self.login("admin", "admin123")
        resp = self.client.get("/api/cmdb/instances/?model=vm")
        self.assertEqual(resp.data["code"], 0)
        # 超管可见来源标记为 super，而非角色订阅
        resp = self.client.get("/api/cmdb/models/")
        vm = next(m for m in resp.data["data"] if m["code"] == "vm")
        self.assertTrue(vm["subscribed"])
        self.assertEqual(vm["subscribe_source"], "super")

    def test_self_subscribe_and_unsubscribe(self):
        self.login("alice", "pass1234")
        denied = self.client.post("/api/cmdb/subscriptions/subscribe/",
                                  {"model": self.vm.id}, format="json")
        self.assertEqual(denied.status_code, 403)
        ModelPermission.objects.create(model=self.vm, role=self.ops_role, can_view=True)
        # 自助订阅
        resp = self.client.post("/api/cmdb/subscriptions/subscribe/",
                                {"model": self.vm.id}, format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        # 重复订阅幂等
        resp = self.client.post("/api/cmdb/subscriptions/subscribe/",
                                {"model": self.vm.id}, format="json")
        self.assertEqual(resp.status_code, 200)
        # 模型列表标记本人订阅
        resp = self.client.get("/api/cmdb/models/")
        vm = next(m for m in resp.data["data"] if m["code"] == "vm")
        self.assertTrue(vm["subscribed"])
        self.assertTrue(vm["self_subscribed"])
        self.assertEqual(vm["subscribe_source"], "self")
        pm = next(m for m in resp.data["data"] if m["code"] == "pm")
        self.assertFalse(pm["subscribed"])
        # 订阅后可查看实例
        resp = self.client.get("/api/cmdb/instances/?model=vm")
        self.assertEqual(resp.data["code"], 0)
        # 取消订阅
        resp = self.client.post("/api/cmdb/subscriptions/unsubscribe/",
                                {"model": self.vm.id}, format="json")
        self.assertEqual(resp.data["code"], 0)
        resp = self.client.get("/api/cmdb/models/")
        vm = next(m for m in resp.data["data"] if m["code"] == "vm")
        self.assertFalse(vm["subscribed"])
        # 未订阅时取消返回 404
        resp = self.client.post("/api/cmdb/subscriptions/unsubscribe/",
                                {"model": self.vm.id}, format="json")
        self.assertEqual(resp.status_code, 404)

    def test_role_subscription_not_cancellable_by_user(self):
        ModelSubscription.objects.create(model=self.vm, role=self.ops_role)
        self.login("alice", "pass1234")
        resp = self.client.get("/api/cmdb/models/")
        vm = next(m for m in resp.data["data"] if m["code"] == "vm")
        self.assertTrue(vm["subscribed"])
        self.assertFalse(vm["self_subscribed"])
        self.assertEqual(vm["subscribe_source"], "role")
        # 角色订阅不能通过自助接口取消
        resp = self.client.post("/api/cmdb/subscriptions/unsubscribe/",
                                {"model": self.vm.id}, format="json")
        self.assertEqual(resp.status_code, 404)
        resp = self.client.get("/api/cmdb/models/")
        vm = next(m for m in resp.data["data"] if m["code"] == "vm")
        self.assertTrue(vm["subscribed"])

    def test_admin_manages_subscriptions(self):
        """管理员可按模型过滤查看全部订阅，并可为用户/角色增删订阅。"""
        ModelSubscription.objects.create(model=self.vm, user=self.user)
        ModelSubscription.objects.create(model=self.vm, role=self.ops_role)
        ModelSubscription.objects.create(model=self.pm, role=self.ops_role)
        self.login("admin", "admin123")

        resp = self.client.get(f"/api/cmdb/subscriptions/?model={self.vm.id}")
        self.assertEqual(resp.status_code, 200)
        rows = resp.data  # list 接口由渲染器包装 {code,data}，resp.data 为原始列表
        self.assertEqual(len(rows), 2)
        self.assertEqual(
            {r["username"] or r["role_name"] for r in rows}, {"alice", "运维"}
        )

        # 创建用户订阅
        resp = self.client.post("/api/cmdb/subscriptions/",
                                {"model": self.pm.id, "user": self.user.id},
                                format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        # 先满足角色查看授权，确保请求进入用户与角色二选一校验。
        ModelPermission.objects.create(model=self.pm, role=self.ops_role, can_view=True)
        resp = self.client.post(
            "/api/cmdb/subscriptions/",
            {"model": self.pm.id, "user": self.user.id, "role": self.ops_role.id},
            format="json")
        self.assertEqual(resp.status_code, 400)

        sub_id = ModelSubscription.objects.get(model=self.pm, user=self.user).id
        resp = self.client.delete(f"/api/cmdb/subscriptions/{sub_id}/")
        self.assertEqual(resp.status_code, 204)
        self.assertFalse(
            ModelSubscription.objects.filter(model=self.pm, user=self.user).exists())

    def test_staff_non_superuser_sees_all_subscriptions(self):
        """is_staff 但非超管的管理员同样能看到全部订阅（与 IsAdminUser 对齐）。"""
        staff = User.objects.create_user(username="bob", password="pass1234",
                                         is_staff=True)
        ModelSubscription.objects.create(model=self.vm, user=self.user)
        ModelSubscription.objects.create(model=self.vm, role=self.ops_role)
        self.login("bob", "pass1234")
        resp = self.client.get("/api/cmdb/subscriptions/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data), 2)
        self.assertTrue(staff.is_staff and not staff.is_superuser)

    def test_normal_user_cannot_manage_subscriptions(self):
        """普通用户：管理接口被拒，列表只见本人相关订阅，自助接口不受影响。"""
        ModelSubscription.objects.create(model=self.vm, user=self.admin)
        ModelSubscription.objects.create(model=self.pm, role=self.ops_role)
        self.login("alice", "pass1234")

        resp = self.client.post("/api/cmdb/subscriptions/",
                                {"model": self.vm.id, "role": self.ops_role.id},
                                format="json")
        self.assertEqual(resp.status_code, 403)
        sub_id = ModelSubscription.objects.get(model=self.vm, user=self.admin).id
        resp = self.client.delete(f"/api/cmdb/subscriptions/{sub_id}/")
        self.assertEqual(resp.status_code, 403)

        # 列表只含本人相关（alice 的角色订阅了 pm）
        resp = self.client.get("/api/cmdb/subscriptions/")
        rows = resp.data
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["role_name"], "运维")

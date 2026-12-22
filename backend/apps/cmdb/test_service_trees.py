import json

from rest_framework.test import APITestCase

from apps.users.models import Role, User
from .models import (
    AssetModel, FieldPermission, InstanceRelation, InstanceValue, ModelRelation,
    ModelRelationBinding, ModelSubscription, ServiceTree,
)


class ServiceTreeTests(APITestCase):
    base = "/api/cmdb/service-trees/"

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(username="admin")
        cls.reader = User.objects.create_user(username="viewer")
        cls.role = Role.objects.create(code="viewer", name="查看")
        cls.reader.roles.add(cls.role)

        def model(code):
            obj = AssetModel.objects.create(code=code, name=code)
            obj.fields.create(code="name", name="名称", field_type="char")
            return obj

        def instance(m, name):
            obj = m.instances.create()
            InstanceValue.objects.create(instance=obj, field=m.fields.get(), value_char=name)
            return obj

        cls.project, cls.system, cls.host = map(model, ["project", "system", "host"])
        cls.a = instance(cls.project, "支付平台")
        cls.b = instance(cls.project, "商城")
        cls.empty = instance(cls.project, "空项目")
        cls.gateway = instance(cls.system, "支付网关")
        cls.settle = instance(cls.system, "结算")
        cls.shop = instance(cls.system, "店铺")
        cls.vm = instance(cls.host, "共享资源")
        cls.link = ModelRelation.objects.create(code="contain", name="包含")
        cls.runs_on = ModelRelation.objects.create(code="run", name="运行于", is_symmetric=True)
        cls.first = ModelRelationBinding.objects.create(
            source_model=cls.project, target_model=cls.system, relation=cls.link)
        cls.second = ModelRelationBinding.objects.create(
            source_model=cls.system, target_model=cls.host, relation=cls.runs_on)
        for a, b in [(cls.a, cls.gateway), (cls.a, cls.settle), (cls.b, cls.shop)]:
            InstanceRelation.objects.create(source=a, target=b, relation=cls.link)
        for a, b in [(cls.gateway, cls.vm), (cls.vm, cls.gateway), (cls.vm, cls.shop)]:
            InstanceRelation.objects.create(source=a, target=b, relation=cls.runs_on)
        # 相同端点，不同的关系类型不能混入
        InstanceRelation.objects.create(source=cls.empty, target=cls.shop, relation=cls.runs_on)
        cls.config = dict(root=cls.project.id, name="业务树", status="published", steps=[
            {"binding": cls.first.id}, {"binding": cls.second.id}
        ])

    def setUp(self):
        self.client.force_authenticate(self.admin)

    def create(self, **overrides):
        res = self.client.post(self.base, {**self.config, **overrides}, format="json")
        self.assertEqual(res.status_code, 201, res.data)
        data = res.data["data"]
        self.url = f"{self.base}{data['id']}/"
        return data

    def browse(self, *path, action="rows", status=200, **params):
        res = self.client.get(self.url + action + "/", {
            "version": 1, "path": ",".join(str(p.pk) for p in path), **params,
        })
        self.assertEqual(res.status_code, status, res.data)
        return res.data["data"]

    def visible(self):
        return self.client.get(self.base + "visible/").data["data"]["trees"]

    def test_tree_scope_and_live_changes(self):
        self.create()
        roots = self.browse(action="nodes")
        self.assertEqual({o["name"] for o in roots["list"]}, {"支付平台", "商城"})
        self.assertTrue(all(o["expandable"] for o in roots["list"]))
        self.assertEqual(self.browse(self.a)["total"], 2)
        self.assertEqual(self.browse(self.a, search="网关")["total"], 1)
        self.assertEqual(self.browse(self.a, search="店铺")["total"], 0)
        query = json.dumps({"conditions": [{"field": "name", "op": "eq", "value": "结算"}]})
        self.assertEqual(self.browse(self.a, query=query)["list"][0]["id"], self.settle.pk)
        self.assertEqual(len(self.browse(self.a, page_size=1)["list"]), 1)
        missing = self.browse(self.a, self.settle)
        self.assertEqual(missing["missing"], "host")
        self.assertEqual(missing["list"][0]["id"], self.settle.pk)
        for parent, child in [(self.a, self.gateway), (self.b, self.shop)]:
            self.assertEqual(self.browse(parent, child)["total"], 1)
            leaf = self.browse(parent, child, self.vm)
            self.assertEqual(leaf["list"][0]["name"], "共享资源")
        self.browse(self.b, self.gateway, status=409)
        self.browse(self.empty, action="nodes", status=409)
        InstanceRelation.objects.filter(source=self.a).delete()
        self.browse(self.a, status=409)
        self.assertEqual(self.browse()["total"], 1)

    def test_preview_reverse_and_invalid_paths(self):
        preview = self.client.post(self.base+"preview/", self.config, format="json").data["data"]
        self.assertEqual((preview["linked"], preview["unlinked"]), (2, 1))
        for steps in [[], [{"binding": self.second.id}],
                      [{"binding": self.first.id}, {"binding": self.first.id, "reverse": True}]]:
            res = self.client.post(self.base, {**self.config, "steps": steps}, format="json")
            self.assertEqual(res.status_code, 400)
        self.create(root=self.system.pk, steps=[{"binding": self.first.pk, "reverse": True}])
        self.assertEqual(self.browse(self.gateway)["list"][0]["id"], self.a.pk)
        self.assertEqual(self.browse(self.shop, self.b)["total"], 1)
        self.browse(self.shop, self.b, self.gateway, status=400)

    def test_subscription_and_readable_fields(self):
        self.create()
        self.client.force_authenticate(self.reader)
        ModelSubscription.objects.create(user=self.reader, model=self.project)
        ModelSubscription.objects.create(role=self.role, model=self.system)
        self.assertEqual(self.visible(), [])
        self.browse(status=403)
        self.browse(action="nodes", status=403)
        for url in (self.base, self.base+"preview/"):
            self.assertEqual(self.client.post(url, self.config, format="json").status_code, 403)
        ModelSubscription.objects.create(role=self.role, model=self.host)
        self.assertEqual(len(self.visible()), 1)
        FieldPermission.objects.create(role=self.role, field=self.system.fields.get(), can_read=False)
        for action in ["rows", "nodes"]:
            self.assertNotIn("支付网关", str(self.browse(self.a, action=action)))
        self.browse(self.a, status=400, search="网关")
        self.assertEqual(self.browse(action="search", keyword="网关"), [])
        for url in [f"instances/{self.gateway.pk}/", f"instances/{self.a.pk}/relations/"]:
            self.assertNotIn("支付网关", str(self.client.get("/api/cmdb/"+url).data))

    def test_publish_rename_disable_delete_and_dependencies(self):
        draft = self.create(status="draft")
        self.assertEqual(self.visible(), [])
        self.browse(status=404)
        draft.update(name="项目树", status="published")
        published = self.client.put(self.url, draft, format="json").data["data"]
        self.assertEqual(self.visible()[0]["name"], "项目树")
        self.assertEqual(self.client.put(self.url, draft, format="json").status_code, 409)
        self.browse(status=409)
        for path in [f"relation-bindings/{self.first.pk}/", f"relations/{self.link.pk}/",
                     f"models/{self.system.pk}/?force=true"]:
            self.assertEqual(self.client.delete("/api/cmdb/"+path).status_code, 409)
        published["status"] = "disabled"
        res = self.client.put(self.url, published, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.visible(), [])
        self.assertEqual(self.client.delete(self.url+"?version=3").status_code, 200)
        self.assertFalse(ServiceTree.objects.exists())
        self.assertEqual(InstanceRelation.objects.count(), 7)

    def test_parallel_models_rollup_search_and_paging(self):
        db = AssetModel.objects.create(code="database", name="数据库")
        db_field = db.fields.create(code="name", name="名称", field_type="char")
        db_inst = db.instances.create()
        InstanceValue.objects.create(instance=db_inst, field=db_field, value_char="交易数据库")
        side = ModelRelationBinding.objects.create(
            source_model=self.system, target_model=db, relation=self.link)
        for parent in (self.gateway, self.settle):
            InstanceRelation.objects.create(source=parent, target=db_inst, relation=self.link)
        self.create(steps=[*self.config["steps"], {"binding": side.pk}])
        preview = self.client.post(self.base+"preview/", {
            **self.config, "steps": [*self.config["steps"], {"binding": side.pk}]
        }, format="json").data["data"]
        self.assertEqual({p[-1] for p in preview["samples"]}, {"共享资源", "交易数据库"})
        summary = self.browse(self.a)
        self.assertEqual(summary["totals"], [
            {"model": self.system.pk, "count": 2},
            {"model": self.host.pk, "count": 1},
            {"model": db.pk, "count": 1},
        ])
        self.assertEqual(self.browse(self.a, target=db.pk)["list"][0]["name"], "交易数据库")
        self.assertEqual(self.browse(self.b, target=db.pk)["total"], 0)
        self.browse(self.a, target=self.project.pk, status=400)
        matches = self.browse(action="search", keyword="交易")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["labels"][0], "支付平台")
        self.assertEqual(matches[0]["labels"][-1], "交易数据库")
        self.assertEqual(self.browse(action="search", keyword="空项目"), [])
        self.assertEqual(self.browse(self.a, self.gateway, action="nodes")["total"], 2)
        for _ in range(50):
            InstanceRelation.objects.create(source=self.gateway, target=self.host.instances.create(),
                                            relation=self.runs_on)
        second = self.browse(self.a, self.gateway, action="nodes", page=2)
        self.assertEqual(second["total"], 52)
        self.assertEqual(len(second["list"]), 2)
        self.assertEqual(second["list"][-1]["model"], db.pk)

    def test_order_invalid_dependencies_and_renamed_assets(self):
        self.create(order=9)
        first = self.url
        early = self.create(name="另一棵树", order=1, steps=[{"binding": self.first.id}])
        self.assertEqual([t["name"] for t in self.visible()], ["另一棵树", "业务树"])
        self.assertEqual(self.client.post(self.base, self.config, format="json").status_code, 409)
        self.assertEqual(self.client.delete(first+"?version=2").status_code, 409)
        self.gateway.values.update(value_char="支付网关新版")
        self.assertIn("支付网关新版", str(self.browse(self.a, action="nodes")))
        self.assertEqual(self.browse(self.a, self.gateway)["list"][0]["name"], "支付网关新版")
        # 非 API 的外部维护若删除依赖，失效的树必须从使用方隐藏。
        self.second.delete()
        self.assertEqual([t["id"] for t in self.visible()], [early["id"]])
        invalid = self.client.get(first).data["data"]
        self.assertTrue(invalid["error"])
        self.assertEqual(self.client.get(first+"nodes/?version=1").status_code, 400)

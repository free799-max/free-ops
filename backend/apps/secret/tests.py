"""密钥管理：加解密、CRUD 权限、引用解析、资源绑定与任务凭证打通的测试。"""

import os
from unittest import mock

from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError
from django.test import TestCase
from rest_framework.test import APITestCase

from apps.cmdb.models import (
    AssetInstance,
    AssetModel,
    InstanceValue,
    ModelSubscription,
)
from apps.cmdb.serializers import (
    read_instance_values,
    record_change,
    validate_instance_data,
    write_instance_values,
)
from apps.users.models import User

from .crypto import decrypt_str, encrypt_str
from .models import Secret, SecretAccessLog, SecretBinding, SecretResource
from .services import (
    REF_PREFIX,
    resolve_bound_secret,
    resolve_secret_ref,
    resolve_value,
)

TEST_KEY = Fernet.generate_key().decode()

with_key = mock.patch.dict(os.environ, {"SECRET_ENCRYPTION_KEY": TEST_KEY})


class CryptoTests(TestCase):
    """Fernet 加解密回环与主密钥缺失报错。"""

    @with_key
    def test_roundtrip(self):
        token = encrypt_str("p@ss w0rd\n第二行")
        self.assertNotIn("p@ss", token)
        self.assertEqual(decrypt_str(token), "p@ss w0rd\n第二行")

    def test_missing_key_raises_at_call_site(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SECRET_ENCRYPTION_KEY", None)
            with self.assertRaises(ImproperlyConfigured):
                encrypt_str("x")
            with self.assertRaises(ImproperlyConfigured):
                decrypt_str("gAAAAA")

    @mock.patch.dict(os.environ, {"SECRET_ENCRYPTION_KEY": "not-a-fernet-key"})
    def test_invalid_key_format(self):
        with self.assertRaises(ImproperlyConfigured):
            encrypt_str("x")

    @with_key
    def test_wrong_key_decrypt_fails(self):
        token = encrypt_str("secret")
        other = Fernet.generate_key().decode()
        with mock.patch.dict(os.environ, {"SECRET_ENCRYPTION_KEY": other}):
            with self.assertRaises(ValueError):
                decrypt_str(token)


@with_key
class SecretApiTests(APITestCase):
    """CRUD 权限矩阵（属主/其他用户/管理员）、value 不泄露、reveal 审计。"""

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="admin", password="admin123", nickname="管理员")
        cls.owner = User.objects.create_user(
            username="owner", password="owner123", nickname="属主")
        cls.other = User.objects.create_user(
            username="other", password="other123", nickname="路人")
        with with_key:
            cls.secret = Secret.objects.create(
                name="db-pass", secret_type="password",
                value=encrypt_str("plain-db-pass"), description="数据库密码",
                created_by=cls.owner)

    def login(self, username, password):
        resp = self.client.post("/api/auth/login/",
                                {"username": username, "password": password})
        token = resp.data["data"]["accessToken"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_list_never_exposes_value(self):
        self.login("owner", "owner123")
        resp = self.client.get("/api/secret/secrets/")
        self.assertEqual(resp.status_code, 200)
        item = resp.data["data"]["list"][0]
        self.assertNotIn("value", item)
        self.assertTrue(item["has_value"])
        self.assertEqual(item["secret_type_label"], "通用密码")
        self.assertEqual(item["created_by_name"], "属主")

    def test_list_scope_owner_vs_admin_all(self):
        self.login("other", "other123")
        resp = self.client.get("/api/secret/secrets/")
        self.assertEqual(resp.data["data"]["total"], 0)
        self.login("admin", "admin123")
        resp = self.client.get("/api/secret/secrets/")
        self.assertEqual(resp.data["data"]["total"], 0)
        resp = self.client.get("/api/secret/secrets/?all=1")
        self.assertEqual(resp.data["data"]["total"], 1)

    def test_options(self):
        self.login("owner", "owner123")
        resp = self.client.get("/api/secret/secrets/options/")
        self.assertEqual(resp.status_code, 200)
        item = resp.data["data"][0]
        self.assertEqual(item["id"], self.secret.id)
        self.assertEqual(item["name"], "db-pass")
        self.assertEqual(item["secret_type"], "password")
        self.assertEqual(item["secret_type_label"], "通用密码")
        self.assertTrue(item["has_value"])
        self.assertEqual(item["username"], "")
        self.assertEqual(item["metadata"], {})

    def test_create_encrypts_and_audits(self):
        self.login("owner", "owner123")
        resp = self.client.post("/api/secret/secrets/",
                                {"name": "api-token", "secret_type": "api_token",
                                 "value": "tok-123", "description": "令牌"},
                                format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertNotIn("value", resp.data["data"])
        secret = Secret.objects.get(name="api-token")
        self.assertNotEqual(secret.value, "tok-123")
        self.assertEqual(decrypt_str(secret.value), "tok-123")
        log = secret.access_logs.get()
        self.assertEqual(log.action, "create")
        self.assertEqual(log.operator, self.owner)

    def test_create_requires_value(self):
        self.login("owner", "owner123")
        resp = self.client.post("/api/secret/secrets/",
                                {"name": "empty"}, format="json")
        self.assertEqual(resp.status_code, 400)

    def test_create_structured_host_account(self):
        """主机账号：账号/端口是元数据，密码才加密；列表/选项可见账号。"""
        self.login("owner", "owner123")
        resp = self.client.post("/api/secret/secrets/", {
            "name": "vm-root", "secret_type": "account_password",
            "username": "root", "fields": {"password": "s3cret"},
            "metadata": {"port": 2222, "become": "sudo"},
            "description": "生产主机 root",
        }, format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        data = resp.data["data"]
        self.assertNotIn("value", data)
        self.assertEqual(data["username"], "root")
        self.assertEqual(data["metadata"], {"port": 2222, "become": "sudo"})
        secret = Secret.objects.get(name="vm-root")
        self.assertEqual(decrypt_str(secret.value), "s3cret")
        reveal = self.client.post(
            f"/api/secret/secrets/{secret.id}/reveal/")
        self.assertEqual(reveal.data["data"]["value"], "s3cret")
        self.assertEqual(reveal.data["data"]["fields"], {"password": "s3cret"})

    def test_create_host_account_requires_username(self):
        self.login("owner", "owner123")
        resp = self.client.post("/api/secret/secrets/", {
            "name": "vm-no-user", "secret_type": "account_password",
            "fields": {"password": "x"},
        }, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("账号", str(resp.data))

    def test_create_composite_requires_all_fields(self):
        self.login("owner", "owner123")
        resp = self.client.post("/api/secret/secrets/", {
            "name": "tls", "secret_type": "tls_cert",
            "fields": {"cert": "CERT"},
        }, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("私钥", str(resp.data))

    def test_create_access_key_requires_ak_id(self):
        self.login("owner", "owner123")
        resp = self.client.post("/api/secret/secrets/", {
            "name": "ak", "secret_type": "access_key",
            "fields": {"secret_access_key": "sk"},
        }, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("AccessKey ID", str(resp.data))

    def test_type_cannot_change_after_create(self):
        self.login("owner", "owner123")
        resp = self.client.patch(
            f"/api/secret/secrets/{self.secret.id}/",
            {"secret_type": "api_token"}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("不可修改", str(resp.data))

    def test_duplicate_name_same_user_rejected(self):
        self.login("owner", "owner123")
        resp = self.client.post("/api/secret/secrets/",
                                {"name": "db-pass", "value": "x"},
                                format="json")
        self.assertEqual(resp.status_code, 400)
        # 不同用户允许同名
        self.login("other", "other123")
        resp = self.client.post("/api/secret/secrets/",
                                {"name": "db-pass", "value": "x"},
                                format="json")
        self.assertEqual(resp.status_code, 201, resp.data)

    def test_update_partial_and_audit_fields(self):
        self.login("owner", "owner123")
        old_value = self.secret.value
        resp = self.client.patch(f"/api/secret/secrets/{self.secret.id}/",
                                 {"description": "新说明"}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.secret.refresh_from_db()
        self.assertEqual(self.secret.description, "新说明")
        self.assertEqual(self.secret.value, old_value)
        log = self.secret.access_logs.filter(action="update").get()
        self.assertIn("description", log.detail)
        self.assertNotIn("value", log.detail)

        resp = self.client.patch(f"/api/secret/secrets/{self.secret.id}/",
                                 {"value": "new-pass"}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.secret.refresh_from_db()
        self.assertEqual(decrypt_str(self.secret.value), "new-pass")
        log = self.secret.access_logs.filter(action="update").latest("id")
        self.assertIn("value", log.detail)

    def test_non_owner_cannot_read_update_delete_reveal(self):
        self.login("other", "other123")
        base = f"/api/secret/secrets/{self.secret.id}/"
        self.assertEqual(self.client.get(base).status_code, 403)
        self.assertEqual(self.client.patch(base, {"description": "x"},
                                           format="json").status_code, 403)
        self.assertEqual(self.client.delete(base).status_code, 403)
        self.assertEqual(self.client.post(f"{base}reveal/").status_code, 403)
        self.assertFalse(SecretAccessLog.objects.filter(
            action="view", operator=self.other).exists())

    def test_admin_manages_any_secret(self):
        self.login("admin", "admin123")
        base = f"/api/secret/secrets/{self.secret.id}/"
        self.assertEqual(self.client.get(base).status_code, 200)
        resp = self.client.post(f"{base}reveal/")
        self.assertEqual(resp.data["data"]["value"], "plain-db-pass")

    def test_reveal_returns_plain_and_audits(self):
        self.login("owner", "owner123")
        resp = self.client.post(f"/api/secret/secrets/{self.secret.id}/reveal/")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["data"]["value"], "plain-db-pass")
        log = self.secret.access_logs.get(action="view")
        self.assertEqual(log.operator, self.owner)
        # GET 不允许查看明文
        self.assertEqual(self.client.get(
            f"/api/secret/secrets/{self.secret.id}/reveal/").status_code, 405)

    def test_delete_keeps_audit_with_name_snapshot(self):
        self.login("owner", "owner123")
        sid = self.secret.id
        resp = self.client.delete(f"/api/secret/secrets/{sid}/")
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Secret.objects.filter(id=sid).exists())
        log = SecretAccessLog.objects.get(action="delete")
        self.assertIsNone(log.secret)
        self.assertEqual(log.secret_name, "db-pass")
        self.assertIn("db-pass", log.detail)

    def test_access_logs_scope(self):
        self.login("owner", "owner123")
        self.client.post(f"/api/secret/secrets/{self.secret.id}/reveal/")
        self.login("other", "other123")
        resp = self.client.get("/api/secret/access-logs/")
        self.assertEqual(resp.data["data"]["total"], 0)
        self.login("admin", "admin123")
        resp = self.client.get("/api/secret/access-logs/")
        self.assertEqual(resp.data["data"]["total"], 1)
        resp = self.client.get("/api/secret/access-logs/?action=view")
        self.assertEqual(resp.data["data"]["total"], 1)
        resp = self.client.get("/api/secret/access-logs/?action=delete")
        self.assertEqual(resp.data["data"]["total"], 0)


@with_key
class ResolveValueTests(TestCase):
    """resolve_value：引用解析 / 明文透传 / 密钥不存在报错 / use 审计。"""

    def test_plaintext_passthrough(self):
        self.assertEqual(resolve_value("plain-pass"), "plain-pass")
        self.assertEqual(resolve_value(""), "")
        self.assertEqual(resolve_value(None), None)
        self.assertEqual(resolve_secret_ref("plain"), None)
        self.assertEqual(resolve_secret_ref("secret://abc"), None)

    def test_resolve_ref_decrypts_and_audits(self):
        secret = Secret.objects.create(
            name="tok", secret_type="api_token",
            value=encrypt_str("real-token"))
        self.assertEqual(resolve_secret_ref(f"secret://{secret.id}"),
                         secret.id)
        plain = resolve_value(f"secret://{secret.id}", source="task:1")
        self.assertEqual(plain, "real-token")
        log = SecretAccessLog.objects.get(action="use")
        self.assertEqual(log.secret, secret)
        self.assertEqual(log.secret_name, "tok")
        self.assertIsNone(log.operator)
        self.assertEqual(log.source, "task:1")

    def test_missing_secret_raises(self):
        with self.assertRaises(ValueError):
            resolve_value("secret://99999")

    def test_deleted_secret_ref_raises(self):
        secret = Secret.objects.create(
            name="gone", secret_type="custom", value=encrypt_str("x"))
        ref = f"{REF_PREFIX}{secret.id}"
        secret.delete()
        with self.assertRaises(ValueError):
            resolve_value(ref)


class CmdbPasswordFieldTests(TestCase):
    """CMDB password 字段不再存值：写入忽略、读取 None、校验与变更记录跳过。"""

    def setUp(self):
        self.model = AssetModel.objects.create(code="db", name="数据库")
        self.model.fields.create(code="name", name="名称", field_type="char")
        self.pass_field = self.model.fields.create(
            code="ssh_password", name="密码", field_type="password",
            required=True)
        self.instance = AssetInstance.objects.create(model=self.model)

    def test_write_ignores_password(self):
        write_instance_values(self.instance, {
            "name": "db-01", "ssh_password": "super-secret"})
        self.assertEqual(read_instance_values(self.instance)["name"], "db-01")
        self.assertFalse(InstanceValue.objects.filter(
            field=self.pass_field).exists())

    def test_validate_drops_password_and_skips_required(self):
        cleaned = validate_instance_data(
            self.model, {"name": "db-01", "ssh_password": "super-secret"})
        self.assertEqual(cleaned, {"name": "db-01"})

    def test_read_returns_none_for_legacy_password_row(self):
        obj = InstanceValue(instance=self.instance, field=self.pass_field)
        obj.value = "legacy-plain"
        obj.save()
        self.assertIsNone(read_instance_values(self.instance)["ssh_password"])
        self.assertIsNone(read_instance_values(
            self.instance, mask_secrets=False)["ssh_password"])

    def test_record_change_skips_password(self):
        diff = []
        write_instance_values(self.instance, {"name": "db-02"}, diff)
        diff.append((self.pass_field, None, "x"))
        change = record_change(self.instance, "update", diff=diff)
        self.assertEqual([c["field"] for c in change.changes], ["name"])
        change = record_change(self.instance, "delete", snapshot={
            "name": "db-02", "ssh_password": "super-secret"})
        self.assertEqual(change.snapshot, {"name": "db-02"})


@with_key
class ResolveBoundSecretTests(TestCase):
    """resolve_bound_secret：实例绑定 > 模型默认 > 落空 None，命中写 use 审计。"""

    def setUp(self):
        self.model = AssetModel.objects.create(code="vm", name="虚拟机")
        self.instance = AssetInstance.objects.create(model=self.model)
        with with_key:
            self.inst_secret = Secret.objects.create(
                name="inst-pass", value=encrypt_str("inst-plain"))
            self.default_secret = Secret.objects.create(
                name="default-pass", value=encrypt_str("default-plain"))

    def resolve(self):
        return resolve_bound_secret(self.model.id, self.instance.id,
                                    "password", source="task:1")

    def test_no_binding_returns_none(self):
        self.assertIsNone(self.resolve())
        self.assertFalse(SecretAccessLog.objects.exists())

    def test_default_fallback(self):
        SecretBinding.objects.create(secret=self.default_secret,
                                     model=self.model, usage="password")
        self.assertEqual(self.resolve(), "default-plain")
        log = SecretAccessLog.objects.get(action="use")
        self.assertEqual(log.secret, self.default_secret)
        self.assertEqual(log.source, "task:1")

    def test_instance_binding_wins_over_default(self):
        SecretBinding.objects.create(secret=self.default_secret,
                                     model=self.model, usage="password")
        SecretBinding.objects.create(secret=self.inst_secret, model=self.model,
                                     instance=self.instance, usage="password")
        self.assertEqual(self.resolve(), "inst-plain")


@with_key
class TaskCredentialBindingTests(TestCase):
    """任务中心凭证解析走 SecretBinding（解密 + use 审计），CMDB 不再存值。"""

    def setUp(self):
        self.vm = AssetModel.objects.create(code="vm", name="虚拟机")
        self.vm.fields.create(code="ip", name="IP", field_type="char",
                              unique_in_model=True)
        self.vm.fields.create(code="ssh_user", name="用户",
                              field_type="char")
        self.vm.fields.create(code="ssh_port", name="端口",
                              field_type="int")
        self.cluster = AssetModel.objects.create(code="k8s_cluster",
                                                 name="K8s 集群")
        self.cluster.fields.create(code="name", name="名称",
                                   field_type="char", unique_in_model=True)
        self.cluster.fields.create(code="api_server", name="API 地址",
                                   field_type="char")

    def _make_vm(self):
        inst = AssetInstance.objects.create(model=self.vm)
        write_instance_values(inst, {"ip": "10.0.0.1", "ssh_user": "root",
                                     "ssh_port": 22})
        return inst

    def _make_secret(self, name, plain, secret_type="password"):
        return Secret.objects.create(name=name, secret_type=secret_type,
                                     value=encrypt_str(plain))

    def test_host_password_via_instance_binding(self):
        from apps.secret.services import resolve_host_credential

        secret = self._make_secret("vm-pass", "real-pass")
        inst = self._make_vm()
        SecretBinding.objects.create(secret=secret, model=self.vm,
                                     instance=inst, usage="password")
        target, error = resolve_host_credential("vm", "10.0.0.1",
                                                source="task:7")
        self.assertIsNone(error)
        self.assertEqual(target["password"], "real-pass")
        self.assertEqual(target["auth_type"], "password")
        log = SecretAccessLog.objects.get(action="use")
        self.assertEqual(log.secret, secret)
        self.assertEqual(log.source, "task:7")

    def test_host_password_via_model_default(self):
        from apps.secret.services import resolve_host_credential

        secret = self._make_secret("vm-pass", "default-pass")
        SecretBinding.objects.create(secret=secret, model=self.vm,
                                     usage="password")
        self._make_vm()
        target, error = resolve_host_credential("vm", "10.0.0.1")
        self.assertIsNone(error)
        self.assertEqual(target["password"], "default-pass")

    def test_host_key_binding_infers_auth_type(self):
        from apps.secret.services import resolve_host_credential

        secret = self._make_secret("vm-key", "PRIVATE KEY", "ssh_key")
        inst = self._make_vm()
        SecretBinding.objects.create(secret=secret, model=self.vm,
                                     instance=inst, usage="ssh_key")
        target, error = resolve_host_credential("vm", "10.0.0.1")
        self.assertIsNone(error)
        self.assertEqual(target["auth_type"], "key")
        self.assertEqual(target["key"], "PRIVATE KEY")

    def test_host_credential_account_and_port_override_cmdb(self):
        """凭证内的账号/端口优先于 CMDB，支持同一台机器不同账号切换。"""
        from apps.secret.services import resolve_host_credential

        secret = Secret.objects.create(
            name="vm-deploy", secret_type="account_password",
            value=encrypt_str("deploy-pass"), username="deploy",
            metadata={"port": 2200, "become": "sudo",
                      "become_user": "root"})
        inst = self._make_vm()
        SecretBinding.objects.create(secret=secret, model=self.vm,
                                     instance=inst, usage="password")
        target, error = resolve_host_credential("vm", "10.0.0.1")
        self.assertIsNone(error)
        self.assertEqual(target["user"], "deploy")
        self.assertEqual(target["port"], 2200)
        self.assertEqual(target["password"], "deploy-pass")
        self.assertEqual(target["become"], "sudo")
        self.assertEqual(target["become_user"], "root")

    def test_host_credential_falls_back_to_cmdb_account(self):
        from apps.secret.services import resolve_host_credential

        secret = self._make_secret("vm-pass", "real-pass")
        inst = self._make_vm()
        SecretBinding.objects.create(secret=secret, model=self.vm,
                                     instance=inst, usage="password")
        target, error = resolve_host_credential("vm", "10.0.0.1")
        self.assertIsNone(error)
        self.assertEqual(target["user"], "root")
        self.assertEqual(target["port"], 22)

    def test_host_missing_binding_errors(self):
        from apps.secret.services import resolve_host_credential

        self._make_vm()
        target, error = resolve_host_credential("vm", "10.0.0.1")
        self.assertIsNone(target)
        self.assertIn("password", error)
        self.assertIn("密钥管理", error)

    def test_kube_token_via_binding(self):
        from apps.secret.services import resolve_kube_credential

        secret = self._make_secret("k8s-token", "kube-token", "api_token")
        inst = AssetInstance.objects.create(model=self.cluster)
        write_instance_values(inst, {"name": "prod",
                                     "api_server": "https://k8s:6443"})
        SecretBinding.objects.create(secret=secret, model=self.cluster,
                                     instance=inst, usage="api_token")
        conf, error = resolve_kube_credential("prod", source="task:9")
        self.assertIsNone(error)
        self.assertEqual(conf["api_token"], "kube-token")
        self.assertEqual(SecretAccessLog.objects.get(action="use").source,
                         "task:9")

    def test_kube_kubeconfig_via_default_binding(self):
        from apps.secret.services import resolve_kube_credential

        secret = self._make_secret("k8s-conf", "apiVersion: v1\n",
                                   "kubeconfig")
        SecretBinding.objects.create(secret=secret, model=self.cluster,
                                     usage="kubeconfig")
        inst = AssetInstance.objects.create(model=self.cluster)
        write_instance_values(inst, {"name": "prod"})
        conf, error = resolve_kube_credential("prod")
        self.assertIsNone(error)
        self.assertEqual(conf["kubeconfig"], "apiVersion: v1\n")

    def test_kube_missing_credential_errors(self):
        from apps.secret.services import resolve_kube_credential

        inst = AssetInstance.objects.create(model=self.cluster)
        write_instance_values(inst, {"name": "prod"})
        conf, error = resolve_kube_credential("prod")
        self.assertIsNone(conf)
        self.assertIn("密钥管理", error)


@with_key
class SecretResourceApiTests(APITestCase):
    """资源接入 API（模型级）：接入幂等、列表计数、移出（含 force）。"""

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="admin", password="admin123", nickname="管理员")
        cls.owner = User.objects.create_user(
            username="owner", password="owner123", nickname="属主")
        with with_key:
            cls.secret = Secret.objects.create(
                name="vm-pass", value=encrypt_str("p1"), created_by=cls.owner)
        cls.model = AssetModel.objects.create(code="vm", name="虚拟机")
        cls.model.fields.create(code="name", name="名称", field_type="char")
        cls.other_model = AssetModel.objects.create(code="db", name="数据库")
        cls.inst1 = AssetInstance.objects.create(model=cls.model)
        cls.inst2 = AssetInstance.objects.create(model=cls.model)

    def login(self, username, password):
        resp = self.client.post("/api/auth/login/",
                                {"username": username, "password": password})
        token = resp.data["data"]["accessToken"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_create_onboard_idempotent(self):
        self.login("owner", "owner123")
        resp = self.client.post("/api/secret/resources/",
                                {"model_id": self.model.id}, format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data["data"]["model_code"], "vm")
        resp = self.client.post("/api/secret/resources/",
                                {"model_id": self.model.id}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["message"], "已接入")
        self.assertEqual(SecretResource.objects.count(), 1)

    def test_batch_onboard_idempotent(self):
        self.login("owner", "owner123")
        resp = self.client.post("/api/secret/resources/batch/", {
            "model_ids": [self.model.id, self.other_model.id, 999999]},
            format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        data = resp.data["data"]
        self.assertEqual(data["created"], 2)
        self.assertEqual(data["skipped"],
                         [{"model_id": 999999, "reason": "模型不存在"}])
        resp = self.client.post("/api/secret/resources/batch/", {
            "model_ids": [self.model.id]}, format="json")
        self.assertEqual(resp.data["data"]["created"], 0)
        self.assertEqual(resp.data["data"]["skipped"][0]["reason"], "已接入")

    def test_list_counts(self):
        self.login("owner", "owner123")
        ModelSubscription.objects.create(model=self.model, user=self.owner)
        SecretResource.objects.create(model=self.model, created_by=self.owner)
        SecretBinding.objects.create(secret=self.secret, model=self.model,
                                     usage="password")
        SecretBinding.objects.create(secret=self.secret, model=self.model,
                                     instance=self.inst1, usage="ssh_key")
        resp = self.client.get("/api/secret/resources/")
        self.assertEqual(resp.data["data"]["total"], 1)
        item = resp.data["data"]["list"][0]
        self.assertEqual(item["model_code"], "vm")
        self.assertEqual(item["instance_count"], 2)
        self.assertEqual(item["binding_count"], 2)
        self.assertEqual(item["created_by_name"], "属主")

    def test_remove_requires_force_with_bindings(self):
        self.login("owner", "owner123")
        resource = SecretResource.objects.create(model=self.model,
                                                 created_by=self.owner)
        SecretBinding.objects.create(secret=self.secret, model=self.model,
                                     instance=self.inst1, usage="password")
        resp = self.client.delete(f"/api/secret/resources/{resource.id}/")
        self.assertEqual(resp.status_code, 409)
        self.assertIn("已配置 1 个凭证", resp.data["message"])
        resp = self.client.delete(
            f"/api/secret/resources/{resource.id}/?force=1")
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(SecretResource.objects.exists())
        self.assertFalse(SecretBinding.objects.exists())

    def test_remove_permission(self):
        resource = SecretResource.objects.create(model=self.model,
                                                 created_by=self.owner)
        self.login("admin", "admin123")
        resp = self.client.delete(f"/api/secret/resources/{resource.id}/")
        self.assertEqual(resp.status_code, 200)


@with_key
class SecretBindingApiTests(APITestCase):
    """凭证关联 API：CRUD/批量/换绑/删除保护/权限与 bind/unbind/rebind 审计。"""

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="admin", password="admin123", nickname="管理员")
        cls.owner = User.objects.create_user(
            username="owner", password="owner123", nickname="属主")
        cls.other = User.objects.create_user(
            username="other", password="other123", nickname="路人")
        with with_key:
            cls.secret = Secret.objects.create(
                name="vm-pass", value=encrypt_str("p1"), created_by=cls.owner)
            cls.secret2 = Secret.objects.create(
                name="vm-pass-2", value=encrypt_str("p2"),
                created_by=cls.owner)
            cls.other_secret = Secret.objects.create(
                name="other-pass", value=encrypt_str("p3"),
                created_by=cls.other)
        cls.model = AssetModel.objects.create(code="vm", name="虚拟机")
        cls.model.fields.create(code="ip", name="IP", field_type="char",
                                unique_in_model=True)
        cls.other_model = AssetModel.objects.create(code="db", name="数据库")
        cls.inst1 = AssetInstance.objects.create(model=cls.model)
        cls.inst2 = AssetInstance.objects.create(model=cls.model)
        cls.other_inst = AssetInstance.objects.create(model=cls.other_model)
        # vm 模型已接入，db 模型未接入
        SecretResource.objects.create(model=cls.model, created_by=cls.owner)

    def login(self, username, password):
        resp = self.client.post("/api/auth/login/",
                                {"username": username, "password": password})
        token = resp.data["data"]["accessToken"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def bind_payload(self, **overrides):
        payload = {"secret_id": self.secret.id, "model_id": self.model.id,
                   "usage": "password"}
        payload.update(overrides)
        return payload

    def test_create_instance_binding_and_audit(self):
        self.login("owner", "owner123")
        resp = self.client.post("/api/secret/bindings/",
                                self.bind_payload(instance_id=self.inst1.id),
                                format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        data = resp.data["data"]
        self.assertEqual(data["scope"], "instance")
        self.assertEqual(data["secret_name"], "vm-pass")
        self.assertEqual(data["model_code"], "vm")
        self.assertEqual(data["usage"], "password")
        self.assertEqual(data["usage_label"], "登录密码")
        self.assertEqual(data["created_by_name"], "属主")
        log = SecretAccessLog.objects.get(action="bind")
        self.assertEqual(log.secret, self.secret)
        self.assertEqual(log.operator, self.owner)

    def test_create_requires_onboarded_model(self):
        self.login("owner", "owner123")
        resp = self.client.post(
            "/api/secret/bindings/",
            self.bind_payload(model_id=self.other_model.id,
                              instance_id=self.other_inst.id),
            format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("未接入密钥管理", resp.data["message"])
        self.assertFalse(SecretBinding.objects.exists())

    def test_create_rejects_invalid_usage(self):
        self.login("owner", "owner123")
        resp = self.client.post("/api/secret/bindings/",
                                self.bind_payload(usage="bogus"),
                                format="json")
        self.assertEqual(resp.status_code, 400)

    def test_create_rejects_incompatible_secret_type(self):
        """密码类型不能绑到 SSH 私钥用途，避免执行时静默拿不到凭证。"""
        self.login("owner", "owner123")
        resp = self.client.post(
            "/api/secret/bindings/",
            self.bind_payload(usage="ssh_key", instance_id=self.inst1.id),
            format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("只能绑定", resp.data["message"])
        self.assertFalse(SecretBinding.objects.exists())

    def test_create_default_binding_when_instance_omitted(self):
        self.login("owner", "owner123")
        resp = self.client.post("/api/secret/bindings/", self.bind_payload(),
                                format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data["data"]["scope"], "default")
        self.assertIsNone(resp.data["data"]["instance"])
        # 模型默认唯一：第二个默认绑定请求转为换绑而不是新建
        resp = self.client.post(
            "/api/secret/bindings/",
            self.bind_payload(secret_id=self.secret2.id), format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["message"], "已换绑")
        self.assertEqual(SecretBinding.objects.count(), 1)
        self.assertEqual(SecretBinding.objects.get().secret, self.secret2)
        self.assertTrue(SecretAccessLog.objects.filter(
            action="rebind").exists())

    def test_default_unique_constraint(self):
        SecretBinding.objects.create(secret=self.secret, model=self.model,
                                     usage="password")
        with self.assertRaises(IntegrityError):
            SecretBinding.objects.create(secret=self.secret2,
                                         model=self.model, usage="password")

    def test_rebind_idempotent_same_secret(self):
        self.login("owner", "owner123")
        self.client.post("/api/secret/bindings/",
                         self.bind_payload(instance_id=self.inst1.id),
                         format="json")
        resp = self.client.post("/api/secret/bindings/",
                                self.bind_payload(instance_id=self.inst1.id),
                                format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["message"], "绑定已存在")
        self.assertEqual(SecretBinding.objects.count(), 1)
        self.assertFalse(SecretAccessLog.objects.filter(
            action="rebind").exists())

    def test_batch_bind(self):
        self.login("owner", "owner123")
        resp = self.client.post(
            "/api/secret/bindings/batch/",
            self.bind_payload(instance_ids=[self.inst1.id, self.inst2.id,
                                            999999]),
            format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        data = resp.data["data"]
        self.assertEqual(len(data["bound"]), 2)
        self.assertEqual(data["rebound"], [])
        self.assertEqual(data["skipped"],
                         [{"instance_id": 999999,
                           "reason": "实例不存在或不属于该模型"}])
        # 重跑：已绑定同密钥的进 skipped
        resp = self.client.post(
            "/api/secret/bindings/batch/",
            self.bind_payload(instance_ids=[self.inst1.id]), format="json")
        self.assertEqual(resp.data["data"]["bound"], [])
        self.assertEqual(resp.data["data"]["skipped"][0]["reason"],
                         "已绑定该密钥")

    def test_batch_bind_skips_model_not_onboarded(self):
        self.login("owner", "owner123")
        resp = self.client.post(
            "/api/secret/bindings/batch/",
            self.bind_payload(model_id=self.other_model.id,
                              instance_ids=[self.other_inst.id]),
            format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["data"]["bound"], [])
        self.assertEqual(resp.data["data"]["skipped"][0]["reason"],
                         "模型未接入密钥管理")

    def test_partial_update_rebind(self):
        self.login("owner", "owner123")
        binding = SecretBinding.objects.create(
            secret=self.secret, model=self.model, instance=self.inst1,
            usage="password")
        resp = self.client.patch(
            f"/api/secret/bindings/{binding.id}/",
            {"secret_id": self.secret2.id}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        binding.refresh_from_db()
        self.assertEqual(binding.secret, self.secret2)
        self.assertEqual(SecretAccessLog.objects.get(
            action="rebind").secret, self.secret2)

    def test_unbind_and_audit(self):
        self.login("owner", "owner123")
        binding = SecretBinding.objects.create(
            secret=self.secret, model=self.model, instance=self.inst1,
            usage="password")
        resp = self.client.delete(f"/api/secret/bindings/{binding.id}/")
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(SecretBinding.objects.exists())
        log = SecretAccessLog.objects.get(action="unbind")
        self.assertEqual(log.secret, self.secret)

    def test_non_owner_cannot_bind_others_secret(self):
        self.login("other", "other123")
        resp = self.client.post("/api/secret/bindings/",
                                self.bind_payload(), format="json")
        self.assertEqual(resp.status_code, 403)
        self.assertFalse(SecretBinding.objects.exists())

    def test_list_scope_and_filters(self):
        SecretBinding.objects.create(secret=self.secret, model=self.model,
                                     instance=self.inst1, usage="password")
        SecretBinding.objects.create(secret=self.other_secret,
                                     model=self.model, usage="password")
        self.login("owner", "owner123")
        resp = self.client.get("/api/secret/bindings/")
        self.assertEqual(resp.data["data"]["total"], 1)
        resp = self.client.get("/api/secret/bindings/?scope=default")
        self.assertEqual(resp.data["data"]["total"], 0)
        resp = self.client.get("/api/secret/bindings/?scope=instance")
        self.assertEqual(resp.data["data"]["total"], 1)
        resp = self.client.get("/api/secret/bindings/?usage=ssh_key")
        self.assertEqual(resp.data["data"]["total"], 0)
        self.login("admin", "admin123")
        resp = self.client.get("/api/secret/bindings/?all=1&scope=default")
        self.assertEqual(resp.data["data"]["total"], 1)

    def test_secret_delete_protection_and_force(self):
        self.login("owner", "owner123")
        SecretBinding.objects.create(secret=self.secret, model=self.model,
                                     instance=self.inst1, usage="password")
        resp = self.client.delete(f"/api/secret/secrets/{self.secret.id}/")
        self.assertEqual(resp.status_code, 409)
        self.assertIn("1 个资源关联", resp.data["message"])
        resp = self.client.delete(
            f"/api/secret/secrets/{self.secret.id}/?force=1")
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(SecretBinding.objects.exists())
        self.assertFalse(Secret.objects.filter(id=self.secret.id).exists())

    def test_secret_list_carries_binding_count(self):
        self.login("owner", "owner123")
        SecretBinding.objects.create(secret=self.secret, model=self.model,
                                     usage="password")
        resp = self.client.get("/api/secret/secrets/")
        counts = {i["name"]: i["binding_count"]
                  for i in resp.data["data"]["list"]}
        self.assertEqual(counts["vm-pass"], 1)
        self.assertEqual(counts["vm-pass-2"], 0)

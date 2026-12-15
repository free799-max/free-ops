from datetime import timedelta

from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from rest_framework.test import APIClient

from apps.users.models import User

from .evaluator import ack_alert, evaluate_rule, run_once
from .ingest import handle_alertmanager
from .models import (
    MonitorAlert, MonitorAlertRule, MonitorDatasource, MonitorResource,
    MonitorSilence,
)
from .services import render_expr


class RenderExprTests(SimpleTestCase):
    def test_placeholders(self):
        self.assertEqual(
            render_expr("rate(x{{match}}[5m])", {"instance": "a"}),
            'rate(x{instance="a"}[5m])')
        self.assertEqual(render_expr("rate(x{{match}}[5m])"),
                         "rate(x[5m])")
        self.assertEqual(
            render_expr('m{a="b"{{match}}}', {"instance": "i"}),
            'm{a="b",instance="i"}')
        self.assertEqual(render_expr('m{a="b"{{match}}}'), 'm{a="b"}')
        self.assertEqual(
            render_expr("m{{match}}", {"instance": 'a"b'}),
            'm{instance="a\\"b"}')

    def test_empty_labels_are_skipped(self):
        self.assertEqual(
            render_expr("m{{match}}", {"instance": "", "job": "node"}),
            'm{job="node"}')


class EvaluatorTests(TestCase):
    def setUp(self):
        self.rule = MonitorAlertRule.objects.create(
            name="CPU 过高", scope="infra", kind="metric",
            expr='100 - avg(rate(node_cpu_seconds_total{mode="idle"}[5m])) * 100',
            operator="gt", threshold=85, for_seconds=0)

    @staticmethod
    def _breach(value=95, instance="h1"):
        return [{"labels": {"instance": instance}, "value": value}]

    def _evaluate(self, rows):
        with unittest_mock() as patcher:
            patcher.return_value = rows
            return evaluate_rule(self.rule)

    def test_fire_then_resolve(self):
        result = self._evaluate(self._breach())
        self.assertEqual(result["fired"], 1)
        alert = MonitorAlert.objects.get(rule=self.rule)
        self.assertEqual(alert.status, "firing")
        self.assertEqual(alert.value, 95)
        self.assertTrue(alert.timeline.filter(action="fired").exists())

        result = self._evaluate(self._breach())
        self.assertEqual(result["fired"], 0)
        self.assertEqual(MonitorAlert.objects.count(), 1)

        result = self._evaluate([])
        alert.refresh_from_db()
        self.assertEqual(alert.status, "resolved")
        self.assertEqual(result["resolved"], 1)

    def test_pending_until_duration(self):
        self.rule.for_seconds = 300
        self.rule.save()
        self._evaluate(self._breach())
        alert = MonitorAlert.objects.get(rule=self.rule)
        self.assertEqual(alert.status, "pending")

        MonitorAlert.objects.filter(pk=alert.pk).update(
            started_at=timezone.now() - timedelta(seconds=301))
        result = self._evaluate(self._breach())
        alert.refresh_from_db()
        self.assertEqual(alert.status, "firing")
        self.assertEqual(result["fired"], 1)

    def test_threshold_not_reached(self):
        result = self._evaluate(self._breach(value=60))
        self.assertEqual(result["fired"], 0)
        self.assertFalse(MonitorAlert.objects.exists())
        self.rule.refresh_from_db()
        self.assertEqual(self.rule.last_state, "ok")

    def test_silence_blocks_new_alert(self):
        MonitorSilence.objects.create(
            name="维护窗口", scope="infra",
            matchers=[{"label": "instance", "value": "h1"}],
            starts_at=timezone.now() - timedelta(hours=1),
            ends_at=timezone.now() + timedelta(hours=1))
        self._evaluate(self._breach())
        self.assertFalse(MonitorAlert.objects.exists())

    def test_run_once_records_errors(self):
        from .clients import MonitorError

        with unittest_mock(side_effect=MonitorError("连接失败")):
            stats = run_once()
        self.assertEqual(stats["errors"], 1)
        self.rule.refresh_from_db()
        self.assertEqual(self.rule.last_state, "error")
        self.assertIn("连接失败", self.rule.last_error)

    def test_ack_alert(self):
        self._evaluate(self._breach())
        user = User.objects.create_user(username="ops", password="pass")
        alert = MonitorAlert.objects.get(rule=self.rule)
        ack_alert(alert, user, "已处理")
        alert.refresh_from_db()
        self.assertEqual(alert.status, "acknowledged")
        self.assertEqual(alert.acked_by, user)
        self.assertTrue(alert.timeline.filter(action="acked").exists())


class IngestTests(TestCase):
    def test_alertmanager_fire_and_resolve(self):
        labels = {"alertname": "DiskFull", "severity": "critical",
                  "instance": "h1", "scope": "infra"}
        result = handle_alertmanager({"alerts": [{
            "status": "firing", "labels": labels,
            "annotations": {"summary": "磁盘将满"},
            "startsAt": "2026-12-10T00:00:00Z",
        }]})
        self.assertEqual(result["created"], 1)
        alert = MonitorAlert.objects.get(source="alertmanager")
        self.assertEqual(alert.summary, "磁盘将满")
        self.assertEqual(alert.status, "firing")

        result = handle_alertmanager({"alerts": [{
            "status": "resolved", "labels": labels,
            "annotations": {},
            "endsAt": "2026-12-10T01:00:00Z",
        }]})
        self.assertEqual(result["resolved"], 1)
        alert.refresh_from_db()
        self.assertEqual(alert.status, "resolved")


class ApiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="monitor-api", password="pass",
            is_staff=True, is_superuser=True)
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_datasource_auth_requires_secret(self):
        response = self.client.post(
            "/api/monitor/datasources/",
            {"name": "prom", "kind": "prometheus",
             "base_url": "http://127.0.0.1:9099", "auth_type": "bearer"},
            format="json")
        self.assertEqual(response.status_code, 400)

    def test_datasource_crud(self):
        response = self.client.post(
            "/api/monitor/datasources/",
            {"name": "prom", "kind": "prometheus",
             "base_url": "http://127.0.0.1:9099/", "enabled": False},
            format="json")
        self.assertEqual(response.status_code, 201)
        payload = response.json()["data"]
        self.assertEqual(payload["base_url"], "http://127.0.0.1:9099")
        listed = self.client.get("/api/monitor/datasources/").json()
        self.assertEqual(listed["data"]["total"], 1)

    def test_overview_without_datasource(self):
        response = self.client.get("/api/monitor/overview/",
                                   {"scope": "infra", "range": "1h"})
        self.assertEqual(response.status_code, 200)
        data = response.json()["data"]
        self.assertTrue(data["errors"])
        self.assertEqual(data["scope"], "infra")

    def test_overview_rejects_unknown_scope(self):
        response = self.client.get("/api/monitor/overview/",
                                   {"scope": "unknown"})
        self.assertEqual(response.status_code, 400)

    def test_rule_crud_and_templates(self):
        response = self.client.post(
            "/api/monitor/alert-rules/",
            {"name": "主机失联", "scope": "infra", "kind": "metric",
             "expr": "1 - up", "operator": "gt", "threshold": 0,
             "for_seconds": 60, "severity": "critical"},
            format="json")
        self.assertEqual(response.status_code, 201)
        templates = self.client.get(
            "/api/monitor/alert-rules/templates/").json()["data"]
        self.assertTrue(templates["templates"])
        self.assertIn("infra", templates["scopes"])

    def test_alert_ack_endpoint(self):
        alert = MonitorAlert.objects.create(
            fingerprint="fp-1", scope="infra", severity="warning",
            status="firing", summary="CPU 高",
            labels={"instance": "h1"})
        response = self.client.post(
            f"/api/monitor/alerts/{alert.id}/ack/",
            {"note": "已知晓"}, format="json")
        self.assertEqual(response.status_code, 200)
        alert.refresh_from_db()
        self.assertEqual(alert.status, "acknowledged")
        self.assertEqual(alert.note, "已知晓")

    def test_resource_import_requires_items(self):
        monitor = MonitorDatasource.objects.create(
            name="prom", kind="prometheus", base_url="http://127.0.0.1:9099",
            enabled=False)
        response = self.client.post(
            "/api/monitor/resources/import/",
            {"scope": "infra", "datasource": monitor.id, "items": []},
            format="json")
        self.assertEqual(response.status_code, 400)
        response = self.client.post(
            "/api/monitor/resources/import/",
            {"scope": "infra", "datasource": monitor.id,
             "items": [{"name": "h1", "kind": "host",
                        "labels": {"instance": "h1"}}]},
            format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(MonitorResource.objects.count(), 1)

    @override_settings(MONITOR_INGEST_TOKEN="secret-token")
    def test_ingest_requires_token(self):
        payload = {"alerts": []}
        response = self.client.post("/api/monitor/ingest/alertmanager/",
                                    payload, format="json")
        self.assertEqual(response.status_code, 401)
        response = self.client.post(
            "/api/monitor/ingest/alertmanager/", payload, format="json",
            HTTP_X_MONITOR_TOKEN="secret-token")
        self.assertEqual(response.status_code, 200)


def unittest_mock(*, side_effect=None):
    """包一层 mock.patch，保持测试代码可读。"""
    from unittest import mock

    return mock.patch(
        "apps.monitor.evaluator.rule_series", side_effect=side_effect)

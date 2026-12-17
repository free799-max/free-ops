import tempfile
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.users.models import Role
from apps.workflow.models import FormDefinition, WorkflowDefinition, WorkflowTask
from apps.workflow.schema import validate_form_schema
from apps.workflow.services import publish_definition

from .models import (
    BusinessCalendar,
    SLAPolicy,
    Ticket,
    TicketCounter,
    TicketType,
)
from .services import scan_sla_breaches

User = get_user_model()


class TicketApiTestBase(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            "admin", password="pass", nickname="管理员", is_staff=True
        )
        self.reporter = User.objects.create_user("reporter", password="pass", nickname="上报人")
        self.approver = User.objects.create_user("approver", password="pass", nickname="审批人")
        self.agent = User.objects.create_user("agent", password="pass", nickname="处理人")
        self.other = User.objects.create_user("other", password="pass", nickname="其他用户")
        self.agent_role = Role.objects.create(code="agent", name="运维处理人")
        self.agent.roles.add(self.agent_role)
        self.client = APIClient()

    def auth(self, user):
        self.client.force_authenticate(user=user)

    def make_form(self, fields=None):
        schema = {
            "fields": fields
            or [
                {"key": "amount", "type": "number", "label": "金额", "required": True},
                {"key": "reason", "type": "input", "label": "原因"},
            ]
        }
        return FormDefinition.objects.create(
            name="变更表单", schema=validate_form_schema(schema)
        )

    def make_workflow(
        self,
        key="change_flow",
        *,
        form=None,
        reject_policy="terminate",
        form_permissions=None,
        approval_mode="any",
        users=None,
    ):
        form = form or self.make_form()
        users = users or [self.approver.id]
        definition = WorkflowDefinition.objects.create(
            key=key,
            name="变更审批",
            form=form,
            flow_model={
                "nodes": [
                    {"id": "start", "type": "start", "name": "发起", "next": "n1"},
                    {
                        "id": "n1",
                        "type": "approval",
                        "name": "审批节点",
                        "approval_mode": approval_mode,
                        "candidate": {"strategy": "USER", "param": {"user_ids": users}},
                        "form_permissions": form_permissions
                        or {"reason": "edit", "amount": "read"},
                        "reject_policy": reject_policy,
                        "next": "end",
                    },
                    {"id": "end", "type": "end", "name": "结束"},
                ]
            },
        )
        return publish_definition(definition)

    def make_type(self, code="change", category="change", **kwargs):
        defaults = {
            "code": code,
            "name": code,
            "category": category,
            "handler_role_codes": ["agent"],
        }
        defaults.update(kwargs)
        return TicketType.objects.create(**defaults)

    def create_ticket(self, ticket_type, **payload):
        data = {
            "type_id": ticket_type.id,
            "title": "测试工单",
            "description": "测试描述",
            "form_data": {"amount": 100, "reason": "init"},
        }
        data.update(payload)
        self.auth(self.reporter)
        return self.client.post("/api/ticket/tickets/", data, format="json")


class TicketApprovalTests(TicketApiTestBase):
    def test_change_ticket_approval_flow_and_form_permissions(self):
        workflow = self.make_workflow()
        ticket_type = self.make_type(workflow_definition=workflow)

        missing = self.create_ticket(ticket_type, form_data={"reason": "x"})
        self.assertEqual(missing.status_code, 400)

        resp = self.create_ticket(ticket_type)
        self.assertEqual(resp.status_code, 201, resp.data)
        ticket_data = resp.json()["data"]
        self.assertEqual(ticket_data["status"], "pending_approval")
        self.assertTrue(ticket_data["ticket_no"].startswith("CHG-"))
        ticket_id = ticket_data["id"]

        self.auth(self.approver)
        todo = self.client.get("/api/workflow/tasks/", {"scope": "todo"})
        self.assertEqual(todo.status_code, 200)
        tasks = todo.json()["data"]["list"]
        self.assertEqual(len(tasks), 1)
        task_id = tasks[0]["id"]

        detail = self.client.get(f"/api/workflow/tasks/{task_id}/")
        self.assertEqual(detail.status_code, 200)
        form_context = detail.json()["data"]["form_context"]
        fields = {f["key"]: f for f in form_context["schema"]["fields"]}
        self.assertEqual(fields["reason"]["permission"], "edit")
        self.assertEqual(fields["amount"]["permission"], "read")

        bad_edit = self.client.post(
            f"/api/workflow/tasks/{task_id}/approve/",
            {"comment": "改金额", "form_data": {"amount": 999}},
            format="json",
        )
        self.assertEqual(bad_edit.status_code, 400)

        ok = self.client.post(
            f"/api/workflow/tasks/{task_id}/approve/",
            {"comment": "同意", "form_data": {"reason": "changed"}},
            format="json",
        )
        self.assertEqual(ok.status_code, 200, ok.data)

        self.auth(self.reporter)
        detail = self.client.get(f"/api/ticket/tickets/{ticket_id}/")
        self.assertEqual(detail.status_code, 200)
        data = detail.json()["data"]
        self.assertEqual(data["status"], "open")
        self.assertEqual(data["workflow_status"], "approved")
        self.assertEqual(data["form_data"]["reason"], "changed")
        self.assertEqual(data["form_data"]["amount"], 100)
        self.assertTrue(any(item["event_type"] == "approval_passed" for item in data["timeline"]))

    def test_reject_return_start_and_resubmit(self):
        workflow = self.make_workflow(key="return_flow", reject_policy="return_start")
        ticket_type = self.make_type(
            code="change_return", category="change", workflow_definition=workflow
        )
        resp = self.create_ticket(ticket_type)
        ticket_id = resp.json()["data"]["id"]

        self.auth(self.approver)
        task = self.client.get("/api/workflow/tasks/", {"scope": "todo"}).json()["data"]["list"][0]
        reject = self.client.post(
            f"/api/workflow/tasks/{task['id']}/reject/",
            {"comment": "请补充原因"},
            format="json",
        )
        self.assertEqual(reject.status_code, 200, reject.data)

        self.auth(self.reporter)
        reporter_todo = self.client.get("/api/workflow/tasks/", {"scope": "todo"}).json()["data"]["list"]
        self.assertEqual(len(reporter_todo), 1)
        self.assertEqual(reporter_todo[0]["node_name"], "重新提交")
        resubmit = self.client.post(
            f"/api/workflow/tasks/{reporter_todo[0]['id']}/approve/",
            {"comment": "已补充", "form_data": {"reason": "updated"}},
            format="json",
        )
        self.assertEqual(resubmit.status_code, 200, resubmit.data)

        self.auth(self.approver)
        todo = self.client.get("/api/workflow/tasks/", {"scope": "todo"}).json()["data"]["list"]
        self.assertEqual(len(todo), 1)
        final = self.client.post(
            f"/api/workflow/tasks/{todo[0]['id']}/approve/",
            {"comment": "通过"},
            format="json",
        )
        self.assertEqual(final.status_code, 200, final.data)

        self.auth(self.reporter)
        data = self.client.get(f"/api/ticket/tickets/{ticket_id}/").json()["data"]
        self.assertEqual(data["status"], "open")
        self.assertEqual(data["form_data"]["reason"], "updated")

    def test_reject_terminate_ticket(self):
        workflow = self.make_workflow(key="reject_flow", reject_policy="terminate")
        ticket_type = self.make_type(
            code="change_reject", category="change", workflow_definition=workflow
        )
        ticket_id = self.create_ticket(ticket_type).json()["data"]["id"]
        self.auth(self.approver)
        task = self.client.get("/api/workflow/tasks/", {"scope": "todo"}).json()["data"]["list"][0]
        reject = self.client.post(
            f"/api/workflow/tasks/{task['id']}/reject/",
            {"comment": "驳回"},
            format="json",
        )
        self.assertEqual(reject.status_code, 200, reject.data)
        self.auth(self.reporter)
        data = self.client.get(f"/api/ticket/tickets/{ticket_id}/").json()["data"]
        self.assertEqual(data["status"], "rejected")


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class TicketLifecycleTests(TicketApiTestBase):
    def test_ticket_lifecycle_permissions_comments_attachments(self):
        ticket_type = self.make_type(code="req", category="service_request")
        resp = self.create_ticket(ticket_type)
        self.assertEqual(resp.status_code, 201, resp.data)
        ticket_id = resp.json()["data"]["id"]
        self.assertEqual(resp.json()["data"]["status"], "open")

        self.auth(self.other)
        self.assertEqual(
            self.client.get("/api/ticket/tickets/").json()["data"]["total"], 0
        )
        self.assertEqual(
            self.client.get(f"/api/ticket/tickets/{ticket_id}/").status_code, 404
        )

        self.auth(self.agent)
        claim = self.client.post(f"/api/ticket/tickets/{ticket_id}/claim/")
        self.assertEqual(claim.status_code, 200, claim.data)
        self.assertEqual(claim.json()["data"]["status"], "in_progress")
        self.assertEqual(claim.json()["data"]["assignee"], self.agent.id)

        comment = self.client.post(
            f"/api/ticket/tickets/{ticket_id}/comments/",
            {"content": "开始处理"},
            format="json",
        )
        self.assertEqual(comment.status_code, 201)
        internal = self.client.post(
            f"/api/ticket/tickets/{ticket_id}/comments/",
            {"content": "内部备注", "is_internal": True},
            format="json",
        )
        self.assertEqual(internal.status_code, 201)

        self.auth(self.reporter)
        comments = self.client.get(f"/api/ticket/tickets/{ticket_id}/comments/").json()["data"]
        self.assertEqual(len(comments), 1)
        self.assertFalse(comments[0]["is_internal"])

        upload = SimpleUploadedFile("note.txt", b"hello", content_type="text/plain")
        self.auth(self.agent)
        attach = self.client.post(
            f"/api/ticket/tickets/{ticket_id}/attachments/",
            {"file": upload},
            format="multipart",
        )
        self.assertEqual(attach.status_code, 201, attach.data)
        attachment_id = attach.json()["data"]["id"]

        self.auth(self.reporter)
        download = self.client.get(f"/api/ticket/attachments/{attachment_id}/download/")
        self.assertEqual(download.status_code, 200)
        self.auth(self.other)
        self.assertEqual(
            self.client.get(f"/api/ticket/attachments/{attachment_id}/download/").status_code,
            404,
        )

        self.auth(self.agent)
        pending = self.client.post(
            f"/api/ticket/tickets/{ticket_id}/pending/",
            {"reason": "等待用户", "note": "等回复"},
            format="json",
        )
        self.assertEqual(pending.status_code, 200)
        self.assertEqual(pending.json()["data"]["status"], "pending")
        ticket = Ticket.objects.get(pk=ticket_id)
        ticket.sla_paused_at = timezone.now() - timedelta(minutes=30)
        ticket.save(update_fields=["sla_paused_at"])
        resume = self.client.post(f"/api/ticket/tickets/{ticket_id}/resume/")
        self.assertEqual(resume.status_code, 200, resume.data)
        ticket.refresh_from_db()
        self.assertGreaterEqual(ticket.sla_paused_seconds, 1790)

        resolve = self.client.post(
            f"/api/ticket/tickets/{ticket_id}/resolve/",
            {"note": "已处理"},
            format="json",
        )
        self.assertEqual(resolve.status_code, 200, resolve.data)
        self.assertEqual(resolve.json()["data"]["status"], "resolved")

        self.auth(self.reporter)
        close = self.client.post(f"/api/ticket/tickets/{ticket_id}/close/")
        self.assertEqual(close.status_code, 200, close.data)
        self.assertEqual(close.json()["data"]["status"], "closed")

        self.auth(self.agent)
        reopen = self.client.post(
            f"/api/ticket/tickets/{ticket_id}/reopen/",
            {"reason": "问题复现"},
            format="json",
        )
        self.assertEqual(reopen.status_code, 200, reopen.data)
        self.assertEqual(reopen.json()["data"]["reopen_count"], 1)

        self.auth(self.reporter)
        cancel = self.client.post(
            f"/api/ticket/tickets/{ticket_id}/cancel/",
            {"reason": "取消"},
            format="json",
        )
        self.assertEqual(cancel.status_code, 200, cancel.data)
        self.assertEqual(cancel.json()["data"]["status"], "canceled")

    def test_update_and_links(self):
        ticket_type = self.make_type(
            code="req2", category="service_request", form=self.make_form()
        )
        first_id = self.create_ticket(ticket_type, title="工单A").json()["data"]["id"]
        second_id = self.create_ticket(ticket_type, title="工单B").json()["data"]["id"]

        self.auth(self.reporter)
        patch = self.client.patch(
            f"/api/ticket/tickets/{first_id}/",
            {"title": "工单A-修改", "form_data": {"amount": 200, "reason": "改"}},
            format="json",
        )
        self.assertEqual(patch.status_code, 200, patch.data)
        self.assertEqual(patch.json()["data"]["title"], "工单A-修改")
        self.assertEqual(patch.json()["data"]["form_data"]["amount"], 200)

        link = self.client.post(
            f"/api/ticket/tickets/{first_id}/links/",
            {"to_ticket": second_id, "link_type": "related"},
            format="json",
        )
        self.assertEqual(link.status_code, 201, link.data)
        links = self.client.get(f"/api/ticket/tickets/{first_id}/links/").json()["data"]
        self.assertEqual(len(links), 1)

    def test_alert_intake_dedupe(self):
        self.make_type(
            code="incident",
            category="incident",
            handler_role_codes=[],
        )
        self.auth(self.admin)
        payload = {
            "fingerprint": "fp-001",
            "severity": "critical",
            "summary": "CPU 使用率过高",
            "description": "node1 CPU 95%",
            "labels": {"instance": "node1"},
        }
        first = self.client.post("/api/ticket/intake/alert/", payload, format="json")
        self.assertEqual(first.status_code, 201, first.data)
        self.assertTrue(first.json()["data"]["created"])
        ticket = first.json()["data"]["ticket"]
        self.assertEqual(ticket["priority"], "urgent")
        self.assertEqual(ticket["source"], "alert")
        self.assertTrue(ticket["ticket_no"].startswith("INC-"))
        second = self.client.post("/api/ticket/intake/alert/", payload, format="json")
        self.assertEqual(second.status_code, 200, second.data)
        self.assertFalse(second.json()["data"]["created"])
        self.assertEqual(second.json()["data"]["ticket"]["id"], ticket["id"])
        self.assertEqual(Ticket.objects.filter(source="alert").count(), 1)

    def test_sla_breach_escalation(self):
        calendar = BusinessCalendar.objects.create(
            name="7x24",
            workdays=[0, 1, 2, 3, 4, 5, 6],
            work_hours=[["00:00", "23:59"]],
        )
        policy = SLAPolicy.objects.create(
            name="默认SLA",
            calendar=calendar,
            response_rules={"medium": 5},
            resolve_rules={"medium": 30},
            escalation_rules=[
                {
                    "event": "response_breach",
                    "raise_priority": True,
                }
            ],
        )
        ticket_type = self.make_type(
            code="incident_sla", category="incident", sla_policy=policy
        )
        resp = self.create_ticket(ticket_type, priority="medium")
        ticket_id = resp.json()["data"]["id"]
        ticket = Ticket.objects.get(pk=ticket_id)
        self.assertIsNotNone(ticket.response_due_at)
        self.assertIsNotNone(ticket.resolve_due_at)
        ticket.response_due_at = timezone.now() - timedelta(minutes=1)
        ticket.save(update_fields=["response_due_at"])
        stats = scan_sla_breaches()
        self.assertGreaterEqual(stats["response"], 1)
        ticket.refresh_from_db()
        self.assertTrue(ticket.response_breached)
        self.assertTrue(ticket.sla_breached)
        self.assertEqual(ticket.priority, "high")
        self.assertTrue(
            ticket.timeline.filter(event_type="sla_response_breach").exists()
        )


    def test_notification_api_and_type_schema(self):
        workflow = self.make_workflow(key="notify_flow")
        ticket_type = self.make_type(
            code="notify_change", category="change", workflow_definition=workflow
        )
        self.auth(self.reporter)
        type_resp = self.client.get(f"/api/ticket/types/{ticket_type.id}/")
        self.assertEqual(type_resp.status_code, 200)
        schema = type_resp.json()["data"]["form_schema"]
        self.assertEqual([field["key"] for field in schema["fields"]], ["amount", "reason"])
        self.assertEqual(type_resp.json()["data"]["start_select_nodes"], [])

        ticket_id = self.create_ticket(ticket_type).json()["data"]["id"]
        self.auth(self.approver)
        unread = self.client.get("/api/ticket/notifications/unread_count/").json()["data"]
        self.assertGreaterEqual(unread["count"], 1)
        notifications = self.client.get("/api/ticket/notifications/").json()["data"]["list"]
        self.assertTrue(notifications)
        target = notifications[0]
        self.assertEqual(target["ticket"], ticket_id)
        read = self.client.post(f"/api/ticket/notifications/{target['id']}/read/")
        self.assertEqual(read.status_code, 200)
        self.assertTrue(read.json()["data"]["is_read"])
        read_all = self.client.post("/api/ticket/notifications/read_all/")
        self.assertEqual(read_all.status_code, 200)
        unread = self.client.get("/api/ticket/notifications/unread_count/").json()["data"]
        self.assertEqual(unread["count"], 0)

    def test_stats_overview(self):
        ticket_type = self.make_type(code="req3", category="service_request")
        self.create_ticket(ticket_type)
        self.auth(self.admin)
        resp = self.client.get("/api/ticket/stats/overview/")
        self.assertEqual(resp.status_code, 200)
        self.assertGreaterEqual(resp.json()["data"]["total"], 1)
        self.assertEqual(resp.json()["data"]["active"], 1)


class SeedDemoTests(APITestCase):
    def test_seed_demo_creates_usable_ticket_flow(self):
        from django.core.management import call_command

        admin = User.objects.create_superuser(
            "seedadmin", password="pass", nickname="演示管理员"
        )
        reporter = User.objects.create_user("seedreporter", password="pass", nickname="演示上报人")
        call_command("seed_ticket_demo")
        self.assertEqual(TicketType.objects.count(), 4)
        self.assertTrue(
            TicketType.objects.get(code="incident").workflow_definition.status == "published"
        )

        self.client = APIClient()
        self.client.force_authenticate(user=reporter)
        ticket_type = TicketType.objects.get(code="incident")
        resp = self.client.post(
            "/api/ticket/tickets/",
            {
                "type_id": ticket_type.id,
                "title": "演示故障工单",
                "description": "接口创建测试",
                "form_data": {"impact_scope": "single", "symptom": "服务无法启动"},
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 201, resp.data)
        ticket_id = resp.json()["data"]["id"]
        self.assertEqual(resp.json()["data"]["status"], "pending_approval")

        self.client.force_authenticate(user=admin)
        tasks = self.client.get(
            "/api/workflow/tasks/",
            {"scope": "todo", "business_type": "ticket", "business_id": ticket_id},
        ).json()["data"]["list"]
        self.assertTrue(tasks)
        approve = self.client.post(
            f"/api/workflow/tasks/{tasks[0]['id']}/approve/",
            {"comment": "同意"},
            format="json",
        )
        self.assertEqual(approve.status_code, 200, approve.data)
        detail = self.client.get(f"/api/ticket/tickets/{ticket_id}/").json()["data"]
        self.assertEqual(detail["status"], "open")
        self.assertIn("allowed_actions", detail)

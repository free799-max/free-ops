from rest_framework.test import APITestCase

from apps.ticket.models import (
    Ticket,
    TicketCategory,
    TicketNotification,
    TicketProcess,
)
from apps.users.models import Role, User


def make_structure(user_id, second_user_id):
    return {
        "nodes": [
            {"id": "start", "type": "start", "position": {"x": 0, "y": 0},
             "data": {"label": "发起"}},
            {"id": "n1", "type": "approval", "position": {"x": 200, "y": 0},
             "data": {"label": "一级审批", "assigneeType": "user",
                      "assignees": [user_id]}},
            {"id": "n2", "type": "approval", "position": {"x": 400, "y": 0},
             "data": {"label": "二级审批", "assigneeType": "user",
                      "assignees": [second_user_id]}},
            {"id": "end", "type": "end", "position": {"x": 600, "y": 0},
             "data": {"label": "结束"}},
        ],
        "edges": [
            {"id": "e1", "source": "start", "target": "n1"},
            {"id": "e2", "source": "n1", "target": "n2"},
            {"id": "e3", "source": "n2", "target": "end"},
        ],
    }


class TicketApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="admin", password="admin123", nickname="管理员")
        cls.creator = User.objects.create_user(
            username="alice", password="pass1234", nickname="发起人小A")
        cls.boss = User.objects.create_user(
            username="bob", password="pass1234", nickname="主管老B")
        cls.ops = User.objects.create_user(
            username="carol", password="pass1234", nickname="运维老C")
        cls.category = TicketCategory.objects.create(
            code="deploy", name="发布部署")
        cls.process = TicketProcess.objects.create(
            name="两级审批", category=cls.category,
            form_fields=[{"key": "reason", "label": "申请事由",
                          "type": "textarea", "required": True,
                          "options": []}],
            structure=make_structure(cls.boss.id, cls.ops.id))

    def login(self, username, password):
        resp = self.client.post("/api/auth/login/",
                                {"username": username, "password": password})
        assert resp.status_code == 200 and resp.data["code"] == 0, resp.data
        token = resp.data["data"]["accessToken"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def create_ticket(self):
        resp = self.client.post(
            "/api/ticket/tickets/",
            {"process": self.process.id, "title": "发布变更",
             "priority": "high",
             "form_data": {"reason": "上线新版本"}},
            format="json")
        assert resp.status_code == 201, resp.data
        return resp.data["data"]

    def test_full_approve_flow(self):
        """创建→一级审批→进入二级→审批→completed，发起人收到 result 站内信。"""
        self.login("alice", "pass1234")
        data = self.create_ticket()
        ticket_id = data["id"]
        self.assertEqual(data["status"], "running")
        self.assertTrue(data["sn"].startswith("TK"))
        self.assertEqual(data["current_assignee_names"], ["主管老B"])
        self.assertEqual(data["my_actions"], ["cancel", "urge", "comment"])

        # 必填校验
        resp = self.client.post(
            "/api/ticket/tickets/",
            {"process": self.process.id, "title": "缺必填", "form_data": {}},
            format="json")
        self.assertEqual(resp.status_code, 400)

        # 一级审批
        self.login("bob", "pass1234")
        resp = self.client.post(f"/api/ticket/tickets/{ticket_id}/approve/",
                                {"comment": "同意"}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["data"]["current_node_name"], "二级审批")
        self.assertEqual(resp.data["data"]["current_assignee_names"],
                         ["运维老C"])

        # 二级审批后完成
        self.login("carol", "pass1234")
        resp = self.client.post(f"/api/ticket/tickets/{ticket_id}/approve/",
                                {}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["data"]["status"], "completed")
        self.assertIsNotNone(resp.data["data"]["finished_at"])

        ticket = Ticket.objects.get(pk=ticket_id)
        self.assertEqual(ticket.status, "completed")
        self.assertTrue(
            TicketNotification.objects.filter(
                user=self.creator, ticket=ticket, type="result",
                title__contains="已完成").exists())
        # 发起人收到两级审批人的待办通知之外的 result 通知；审批人收到 todo
        self.assertTrue(
            TicketNotification.objects.filter(
                user=self.boss, ticket=ticket, type="todo").exists())
        # 已结束后不能再操作
        resp = self.client.post(f"/api/ticket/tickets/{ticket_id}/approve/",
                                {}, format="json")
        self.assertEqual(resp.status_code, 400)

    def test_reject_notifies_creator(self):
        self.login("alice", "pass1234")
        ticket_id = self.create_ticket()["id"]
        self.login("bob", "pass1234")
        resp = self.client.post(f"/api/ticket/tickets/{ticket_id}/reject/",
                                {"comment": "风险太大"}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["data"]["status"], "rejected")
        self.assertTrue(
            TicketNotification.objects.filter(
                user=self.creator, ticket_id=ticket_id, type="result",
                title__contains="被拒绝").exists())

    def test_transfer(self):
        self.login("alice", "pass1234")
        ticket_id = self.create_ticket()["id"]
        self.login("bob", "pass1234")
        resp = self.client.post(
            f"/api/ticket/tickets/{ticket_id}/transfer/",
            {"target_user": self.ops.id, "comment": "帮我看下"}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["data"]["current_assignee_names"],
                         ["运维老C"])
        self.assertTrue(
            TicketNotification.objects.filter(
                user=self.ops, ticket_id=ticket_id, type="todo").exists())

    def test_non_assignee_cannot_approve(self):
        self.login("alice", "pass1234")
        ticket_id = self.create_ticket()["id"]
        self.login("carol", "pass1234")
        resp = self.client.post(f"/api/ticket/tickets/{ticket_id}/approve/",
                                {}, format="json")
        self.assertEqual(resp.status_code, 403)

    def test_manage_scope_requires_staff(self):
        self.login("alice", "pass1234")
        resp = self.client.get("/api/ticket/tickets/?scope=manage")
        self.assertEqual(resp.status_code, 403)
        self.login("admin", "admin123")
        resp = self.client.get("/api/ticket/tickets/?scope=manage")
        self.assertEqual(resp.status_code, 200)

    def test_process_validate_action(self):
        self.login("admin", "admin123")
        bad = {"nodes": [{"id": "s", "type": "start",
                          "position": {"x": 0, "y": 0}, "data": {}},
                         {"id": "a", "type": "approval",
                          "position": {"x": 1, "y": 0}, "data": {}}],
               "edges": []}
        resp = self.client.post(
            f"/api/ticket/processes/{self.process.id}/validate/",
            {"structure": bad}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.data["data"]["valid"])
        self.assertTrue(resp.data["data"]["errors"])
        # 缺省用库里的结构
        resp = self.client.post(
            f"/api/ticket/processes/{self.process.id}/validate/",
            {}, format="json")
        self.assertTrue(resp.data["data"]["valid"])

    def test_approvals_todo_done_and_notifications(self):
        self.login("alice", "pass1234")
        ticket_id = self.create_ticket()["id"]

        self.login("bob", "pass1234")
        resp = self.client.get("/api/ticket/approvals/todo/")
        self.assertEqual(resp.data["data"]["total"], 1)

        resp = self.client.get("/api/ticket/notifications/unread-count/")
        self.assertEqual(resp.data["data"]["count"], 1)
        notice = TicketNotification.objects.get(user=self.boss)
        resp = self.client.post(
            f"/api/ticket/notifications/{notice.id}/read/")
        self.assertEqual(resp.status_code, 200)
        resp = self.client.get("/api/ticket/notifications/unread-count/")
        self.assertEqual(resp.data["data"]["count"], 0)

        self.client.post(f"/api/ticket/tickets/{ticket_id}/approve/",
                         {}, format="json")
        resp = self.client.get("/api/ticket/approvals/done/")
        self.assertEqual(resp.data["data"]["total"], 1)
        # 不能操作别人的站内信
        other = TicketNotification.objects.create(
            user=self.creator, type="todo", title="x", content="y")
        resp = self.client.post(f"/api/ticket/notifications/{other.id}/read/")
        self.assertEqual(resp.status_code, 404)

    def test_scope_lists(self):
        self.login("alice", "pass1234")
        ticket_id = self.create_ticket()["id"]
        resp = self.client.get("/api/ticket/tickets/")
        self.assertEqual(resp.data["data"]["total"], 1)
        self.login("bob", "pass1234")
        resp = self.client.get("/api/ticket/tickets/?scope=done")
        self.assertEqual(resp.data["data"]["total"], 0)
        self.client.post(f"/api/ticket/tickets/{ticket_id}/approve/",
                         {}, format="json")
        resp = self.client.get("/api/ticket/tickets/?scope=done")
        self.assertEqual(resp.data["data"]["total"], 1)

    def test_stats_overview(self):
        self.login("alice", "pass1234")
        self.create_ticket()
        resp = self.client.get("/api/ticket/stats/overview/")
        self.assertEqual(resp.status_code, 200)
        data = resp.data["data"]
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["running"], 1)
        self.assertEqual(data["today_created"], 1)
        self.assertEqual(len(data["trend"]), 30)
        self.assertEqual(data["by_category"][0]["name"], "发布部署")

    def test_urge_throttle(self):
        self.login("alice", "pass1234")
        ticket_id = self.create_ticket()["id"]
        resp = self.client.post(f"/api/ticket/tickets/{ticket_id}/urge/",
                                {}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(
            TicketNotification.objects.filter(
                user=self.boss, ticket_id=ticket_id, type="urge").exists())
        resp = self.client.post(f"/api/ticket/tickets/{ticket_id}/urge/",
                                {}, format="json")
        self.assertEqual(resp.status_code, 400)

    def test_cancel_only_creator(self):
        self.login("alice", "pass1234")
        ticket_id = self.create_ticket()["id"]
        self.login("bob", "pass1234")
        resp = self.client.post(f"/api/ticket/tickets/{ticket_id}/cancel/",
                                {}, format="json")
        self.assertEqual(resp.status_code, 403)
        self.login("alice", "pass1234")
        resp = self.client.post(f"/api/ticket/tickets/{ticket_id}/cancel/",
                                {}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["data"]["status"], "canceled")

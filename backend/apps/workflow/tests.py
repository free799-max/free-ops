from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.users.models import Role
from .engine import (
    WorkflowError,
    add_sign,
    approve_task,
    cancel_instance,
    delegate_task,
    process_timeouts_and_reminders,
    reject_task,
    start_process,
    transfer_task,
)
from .models import (
    FormDefinition,
    UserGroup,
    UserGroupMember,
    WorkflowDefinition,
    WorkflowTask,
)
from .schema import evaluate_condition, validate_form_schema
from .services import publish_definition

User = get_user_model()


class WorkflowTestBase(TestCase):
    def setUp(self):
        self.u1 = User.objects.create_user("u1", password="pass", nickname="发起人")
        self.u2 = User.objects.create_user("u2", password="pass", nickname="审批人A")
        self.u3 = User.objects.create_user("u3", password="pass", nickname="审批人B")

    def make_form(self, fields=None):
        schema = {"fields": fields or [
            {"key": "amount", "type": "number", "label": "金额", "required": True},
            {"key": "reason", "type": "input", "label": "原因", "required": False},
        ]}
        return FormDefinition.objects.create(name="测试表单", schema=validate_form_schema(schema))

    def make_workflow(self, form, nodes):
        definition = WorkflowDefinition.objects.create(
            key="test_flow",
            name="测试流程",
            form=form,
            flow_model={"nodes": nodes},
        )
        return publish_definition(definition)

    def simple_nodes(self, approval_overrides=None, reject_policy="terminate"):
        approval = {
            "id": "n1",
            "type": "approval",
            "name": "审批",
            "approval_mode": "any",
            "candidate": {"strategy": "USER", "param": {"user_ids": [self.u2.id]}},
            "next": "end",
            "reject_policy": reject_policy,
        }
        if approval_overrides:
            approval.update(approval_overrides)
        return [
            {"id": "start", "type": "start", "name": "发起", "next": "n1"},
            approval,
            {"id": "end", "type": "end", "name": "结束"},
        ]


class SchemaTests(TestCase):
    def test_condition_dsl(self):
        context = {"priority": "urgent", "form_data": {"amount": 5000}, "amount": 5000}
        self.assertTrue(evaluate_condition({"field": "priority", "op": "eq", "value": "urgent"}, context))
        self.assertTrue(evaluate_condition({"field": "amount", "op": "gte", "value": 1000}, context))
        self.assertTrue(
            evaluate_condition(
                {"all": [
                    {"field": "priority", "op": "in", "value": ["urgent", "high"]},
                    {"any": [
                        {"field": "amount", "op": "lt", "value": 100},
                        {"field": "amount", "op": "gt", "value": 1000},
                    ]},
                ]},
                context,
            )
        )


class WorkflowEngineTests(WorkflowTestBase):
    def test_linear_approval_and_form_permissions(self):
        form = self.make_form()
        definition = self.make_workflow(
            form,
            self.simple_nodes(
                {
                    "form_permissions": {"reason": "edit", "amount": "read"},
                }
            ),
        )
        instance = start_process(
            definition=definition,
            start_user=self.u1,
            form_data={"amount": 100, "reason": "init"},
        )
        self.assertEqual(instance.status, "running")
        task = WorkflowTask.objects.get(instance=instance)
        self.assertEqual(task.assignees.get().user_id, self.u2.id)

        with self.assertRaises(WorkflowError):
            approve_task(task.id, self.u3, comment="越权")

        with self.assertRaises(WorkflowError):
            approve_task(task.id, self.u2, form_data={"amount": 999})

        approve_task(
            task.id,
            self.u2,
            comment="同意",
            form_data={"reason": "updated"},
        )
        instance.refresh_from_db()
        self.assertEqual(instance.status, "approved")
        self.assertEqual(instance.form_data["reason"], "updated")
        self.assertEqual(instance.form_data["amount"], 100)
        self.assertTrue(instance.logs.filter(action="approve").exists())

    def test_condition_branch(self):
        form = self.make_form()
        nodes = [
            {"id": "start", "type": "start", "name": "发起", "next": "cond"},
            {
                "id": "cond",
                "type": "condition",
                "name": "金额判断",
                "branches": [
                    {
                        "when": {"field": "amount", "op": "gte", "value": 1000},
                        "next": "n_high",
                    },
                    {"default": True, "next": "n_low"},
                ],
            },
            {
                "id": "n_high",
                "type": "approval",
                "name": "大额审批",
                "approval_mode": "any",
                "candidate": {"strategy": "USER", "param": {"user_ids": [self.u2.id]}},
                "next": "end",
            },
            {
                "id": "n_low",
                "type": "approval",
                "name": "小额审批",
                "approval_mode": "any",
                "candidate": {"strategy": "USER", "param": {"user_ids": [self.u3.id]}},
                "next": "end",
            },
            {"id": "end", "type": "end", "name": "结束"},
        ]
        definition = self.make_workflow(form, nodes)
        low = start_process(definition=definition, start_user=self.u1, form_data={"amount": 10})
        low_task = WorkflowTask.objects.get(instance=low)
        self.assertEqual(low_task.candidate_strategy, "USER")
        self.assertEqual(low_task.assignees.get().user_id, self.u3.id)
        high = start_process(definition=definition, start_user=self.u1, form_data={"amount": 5000})
        high_task = WorkflowTask.objects.get(instance=high)
        self.assertEqual(high_task.assignees.get().user_id, self.u2.id)

    def test_all_and_sequential_modes(self):
        form = self.make_form()
        definition = self.make_workflow(
            form,
            self.simple_nodes(
                {
                    "approval_mode": "all",
                    "candidate": {"strategy": "USER", "param": {"user_ids": [self.u2.id, self.u3.id]}},
                }
            ),
        )
        instance = start_process(definition=definition, start_user=self.u1, form_data={"amount": 1})
        task = WorkflowTask.objects.get(instance=instance)
        approve_task(task.id, self.u2, comment="A同意")
        task.refresh_from_db()
        self.assertEqual(task.status, "pending")
        approve_task(task.id, self.u3, comment="B同意")
        instance.refresh_from_db()
        self.assertEqual(instance.status, "approved")

        definition2 = WorkflowDefinition.objects.create(
            key="seq_flow",
            name="依次审批",
            form=form,
            flow_model={
                "nodes": self.simple_nodes(
                    {
                        "approval_mode": "sequential",
                        "candidate": {"strategy": "USER", "param": {"user_ids": [self.u2.id, self.u3.id]}},
                    }
                )
            },
        )
        publish_definition(definition2)
        instance2 = start_process(definition=definition2, start_user=self.u1, form_data={"amount": 2})
        task2 = WorkflowTask.objects.get(instance=instance2)
        assignees = list(task2.assignees.order_by("order"))
        self.assertEqual(assignees[0].status, "pending")
        self.assertEqual(assignees[1].status, "waiting")
        approve_task(task2.id, self.u2, comment="第一步")
        assignees[1].refresh_from_db()
        self.assertEqual(assignees[1].status, "pending")
        approve_task(task2.id, self.u3, comment="第二步")
        instance2.refresh_from_db()
        self.assertEqual(instance2.status, "approved")

    def test_reject_return_start_and_resubmit(self):
        form = self.make_form()
        definition = self.make_workflow(
            form,
            self.simple_nodes({"reject_policy": "return_start"}),
        )
        instance = start_process(
            definition=definition,
            start_user=self.u1,
            form_data={"amount": 100, "reason": "first"},
        )
        task = WorkflowTask.objects.get(instance=instance)
        reject_task(task.id, self.u2, comment="补充原因")
        instance.refresh_from_db()
        self.assertEqual(instance.status, "running")
        resubmit_task = WorkflowTask.objects.get(instance=instance, status="pending")
        self.assertEqual(resubmit_task.assignees.get().user_id, self.u1.id)
        self.assertEqual(resubmit_task.node_name, "重新提交")
        approve_task(
            resubmit_task.id,
            self.u1,
            comment="已补充",
            form_data={"reason": "second"},
        )
        instance.refresh_from_db()
        self.assertEqual(instance.status, "running")
        next_task = WorkflowTask.objects.get(instance=instance, status="pending")
        self.assertEqual(next_task.assignees.get().user_id, self.u2.id)
        approve_task(next_task.id, self.u2, comment="通过")
        instance.refresh_from_db()
        self.assertEqual(instance.status, "approved")
        self.assertEqual(instance.form_data["reason"], "second")

    def test_reject_terminate(self):
        form = self.make_form()
        definition = self.make_workflow(form, self.simple_nodes())
        instance = start_process(definition=definition, start_user=self.u1, form_data={"amount": 1})
        task = WorkflowTask.objects.get(instance=instance)
        reject_task(task.id, self.u2, comment="不行")
        instance.refresh_from_db()
        self.assertEqual(instance.status, "rejected")

    def test_candidate_strategies_and_empty_fallback(self):
        form = self.make_form(
            [
                {"key": "amount", "type": "number", "label": "金额", "required": True},
                {"key": "approver", "type": "user", "label": "审批人"},
            ]
        )
        nodes = [
            {"id": "start", "type": "start", "name": "发起", "next": "n1"},
            {
                "id": "n1",
                "type": "approval",
                "name": "表单审批人",
                "approval_mode": "any",
                "candidate": {"strategy": "FORM_USER", "param": {"field": "approver"}},
                "empty_policy": {"strategy": "AUTO_APPROVE"},
                "next": "end",
            },
            {"id": "end", "type": "end", "name": "结束"},
        ]
        definition = self.make_workflow(form, nodes)
        instance = start_process(
            definition=definition,
            start_user=self.u1,
            form_data={"amount": 1, "approver": self.u3.id},
        )
        task = WorkflowTask.objects.get(instance=instance)
        self.assertEqual(task.assignees.get().user_id, self.u3.id)

        instance2 = start_process(
            definition=definition,
            start_user=self.u1,
            form_data={"amount": 1},
        )
        instance2.refresh_from_db()
        self.assertEqual(instance2.status, "approved")

    def test_role_and_group_strategies(self):
        role = Role.objects.create(code="approver_role", name="审批角色")
        self.u2.roles.add(role)
        group = UserGroup.objects.create(name="审批组", code="approver_group")
        UserGroupMember.objects.create(group=group, user=self.u3, is_leader=True)
        form = self.make_form()
        nodes = [
            {"id": "start", "type": "start", "name": "发起", "next": "n1"},
            {
                "id": "n1",
                "type": "approval",
                "name": "角色审批",
                "approval_mode": "any",
                "candidate": {"strategy": "ROLE", "param": {"role_codes": ["approver_role"]}},
                "next": "n2",
            },
            {
                "id": "n2",
                "type": "approval",
                "name": "组审批",
                "approval_mode": "any",
                "candidate": {"strategy": "USER_GROUP", "param": {"group_ids": [group.id]}},
                "next": "end",
            },
            {"id": "end", "type": "end", "name": "结束"},
        ]
        definition = self.make_workflow(form, nodes)
        instance = start_process(definition=definition, start_user=self.u1, form_data={"amount": 1})
        task1 = WorkflowTask.objects.get(instance=instance, node_id="n1")
        self.assertEqual(task1.assignees.get().user_id, self.u2.id)
        approve_task(task1.id, self.u2, comment="ok")
        task2 = WorkflowTask.objects.get(instance=instance, node_id="n2")
        self.assertEqual(task2.assignees.get().user_id, self.u3.id)

    def test_transfer_delegate_add_sign(self):
        form = self.make_form()
        definition = self.make_workflow(
            form,
            self.simple_nodes(
                {
                    "approval_mode": "all",
                    "candidate": {"strategy": "USER", "param": {"user_ids": [self.u2.id]}},
                }
            ),
        )
        instance = start_process(definition=definition, start_user=self.u1, form_data={"amount": 1})
        task = WorkflowTask.objects.get(instance=instance)
        transfer_task(task.id, self.u2, self.u3.id, comment="转办")
        assignee = task.assignees.get()
        self.assertEqual(assignee.user_id, self.u3.id)
        transfer_task(task.id, self.u3, self.u2.id, comment="转回")
        delegate_task(task.id, self.u2, self.u3.id, comment="委派")
        self.assertTrue(task.assignees.filter(kind="delegate", user=self.u3).exists())
        approve_task(task.id, self.u3, comment="委派意见")
        original = task.assignees.get(kind="normal")
        self.assertEqual(original.status, "pending")
        add_sign(task.id, self.u2, [self.u1.id], placement="after", comment="加签")
        self.assertTrue(task.assignees.filter(user=self.u1, status="pending").exists())
        approve_task(task.id, self.u2, comment="同意")
        task.refresh_from_db()
        self.assertEqual(task.status, "pending")
        approve_task(task.id, self.u1, comment="加签同意")
        instance.refresh_from_db()
        self.assertEqual(instance.status, "approved")

    def test_cancel_and_terminate_permissions(self):
        form = self.make_form()
        definition = self.make_workflow(form, self.simple_nodes())
        instance = start_process(definition=definition, start_user=self.u1, form_data={"amount": 1})
        with self.assertRaises(WorkflowError):
            cancel_instance(instance.id, self.u2, reason="越权")
        cancel_instance(instance.id, self.u1, reason="不需要了")
        instance.refresh_from_db()
        self.assertEqual(instance.status, "canceled")

        instance2 = start_process(definition=definition, start_user=self.u1, form_data={"amount": 1})
        with self.assertRaises(WorkflowError):
            cancel_instance(instance2.id, self.u1, reason="终止", action="terminate")
        self.u1.is_staff = True
        self.u1.save()
        cancel_instance(instance2.id, self.u1, reason="管理员终止", action="terminate")
        instance2.refresh_from_db()
        self.assertEqual(instance2.status, "terminated")

    def test_timeout_auto_approve_and_reminder(self):
        form = self.make_form()
        definition = self.make_workflow(
            form,
            self.simple_nodes(
                {
                    "timeout": {"minutes": 10, "action": "approve"},
                    "remind": {"minutes": 5},
                }
            ),
        )
        instance = start_process(definition=definition, start_user=self.u1, form_data={"amount": 1})
        task = WorkflowTask.objects.get(instance=instance)
        past = timezone.now() - timedelta(minutes=10)
        task.remind_at = past
        task.save(update_fields=["remind_at"])
        stats = process_timeouts_and_reminders()
        self.assertGreaterEqual(stats["reminders"], 1)
        task.refresh_from_db()
        self.assertEqual(task.remind_count, 1)
        task.due_at = past
        task.save(update_fields=["due_at"])
        stats = process_timeouts_and_reminders()
        self.assertGreaterEqual(stats["timeouts"], 1)
        instance.refresh_from_db()
        self.assertEqual(instance.status, "approved")

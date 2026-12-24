import copy
import json
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.db import close_old_connections, transaction
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.cmdb.models import (
    AssetInstance, AssetModel, InstanceValue, ModelField, ModelSubscription,
)
from apps.task.engines.ansible import AnsibleEngine
from apps.task.engines.base import EngineError, ExecutionContext
from apps.task.engines.terraform import TerraformEngine
from apps.task.models import (
    TaskEnvironment, TaskFlow, TaskFlowNodeRun, TaskFlowRun, TaskFlowVersion,
    TaskProject, TaskRepository, TaskRun, TaskSchedule, TaskTemplate, WorkPool,
)
from apps.task.services import flow_engine, queue
from apps.task.services.flow_graph import (
    render_binding, render_params_mapping, validate_flow_graph,
)
from apps.task.services.inventory import TargetValidationError
from apps.task.services.logs import RunLogger
from apps.task.services.outputs import extract_declared_outputs
from apps.task.services.variables import VariableError, validate_input_values
from apps.users.models import User


def node(node_id, ntype, data=None):
    labels = {"start": "开始", "end": "结束"}
    payload = {"label": labels.get(ntype, node_id)}
    payload.update(data or {})
    return {"id": node_id, "type": ntype, "position": {"x": 0, "y": 0}, "data": payload}


def edge(source, target, data=None):
    return {
        "id": f"e_{source}_{target}", "type": "custom",
        "source": source, "target": target, "data": data or {},
    }


def graph_of(nodes, edges):
    return {"nodes": nodes, "edges": edges}


def ensure_pools():
    for name, title in (
        ("default", "自动化执行"), ("cmdb", "资产同步"),
        ("monitor", "监控告警"), ("jenkins", "发布日志"), ("hook", "CMDB 触发器"),
    ):
        WorkPool.objects.get_or_create(name=name, defaults={"title": title})


class OutputAndVariableTests(TestCase):
    def test_extract_whitelist_sensitive_and_secret_ref(self):
        schema = [
            {"name": "ip", "type": "string", "required": True},
            {"name": "token_out", "type": "string", "sensitive": True},
            {"name": "secret_ref", "type": "string"},
        ]
        raw = {
            "ip": "10.0.0.8", "token_out": "plain-secret",
            "secret_ref": "secret://12", "password": "bad",
            "extra": "ignored",
        }
        result = extract_declared_outputs(
            schema, raw, tf_sensitive={"token_out"}, secret_values=["plain-secret"])
        self.assertEqual(result, {"ip": "10.0.0.8", "secret_ref": "secret://12"})

        self.assertEqual(
            extract_declared_outputs(
                [{"name": "password", "type": "string", "sensitive": True}], {"password": "x"}),
            {})

    def test_extract_required_missing_and_secret_leak_fail(self):
        schema = [{"name": "ip", "type": "string", "required": True}]
        with self.assertRaisesMessage(ValueError, "ip"):
            extract_declared_outputs(schema, {})
        with self.assertRaisesMessage(ValueError, "敏感"):
            extract_declared_outputs(
                schema, {"ip": "prefix-supersecret"}, secret_values=["supersecret"])

    def test_validate_input_values_strict_and_sensitive(self):
        schema = [
            {"name": "env", "type": "choice", "choices": ["dev", "prod"], "required": True},
            {"name": "count", "type": "number", "default": 2},
            {"name": "token", "type": "secret", "required": True},
        ]
        clean, sensitive = validate_input_values(
            schema, {"env": "prod", "count": 4, "token": "secret://9"})
        self.assertEqual(clean, {"env": "prod", "count": 4, "token": "secret://9"})
        self.assertEqual(sensitive, {"token"})
        with self.assertRaises(VariableError):
            validate_input_values(schema, {"env": "prod", "token": "plaintext"})
        with self.assertRaises(VariableError):
            validate_input_values(schema, {"env": "prod", "token": "secret://1", "extra": 1})

    def test_ansible_collect_outputs_from_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            out_file = ws / "outputs.json"
            out_file.write_text(json.dumps({
                "private_ip": "10.1.2.3", "password": "pw-supersecret"}), encoding="utf-8")
            template = mock.Mock()
            template.output_schema = [
                {"name": "private_ip", "type": "string", "required": True},
                {"name": "password", "type": "string"},
            ]
            run = mock.Mock()
            ctx = ExecutionContext(
                run=run, template=template, workspace=ws, repo_root=ws, workdir=ws,
                context={}, sensitive_names=set(), secret_values=["pw-supersecret"],
                logger=mock.Mock(), deadline=timezone.now() + timedelta(minutes=5),
                env={"TASK_OUTPUT_FILE": str(out_file)})
            outputs = AnsibleEngine().collect_outputs(ctx)
            self.assertEqual(outputs, {"private_ip": "10.1.2.3"})

            out_file.unlink()
            with self.assertRaises(EngineError):
                AnsibleEngine().collect_outputs(ctx)

    def test_terraform_collect_outputs_and_state_key_render(self):
        template = mock.Mock()
        template.output_schema = [
            {"name": "instance_id", "type": "string", "required": True},
            {"name": "password", "type": "string"},
        ]
        template.engine_options = {"state_key": "vms/{{ env }}/{{ hostname }}.tfstate"}
        template.pk = 3
        template.project_id = 2
        template.environment = None
        ctx = mock.Mock()
        ctx.template = template
        ctx.extras = {"terraform_bin": "terraform", "tf_workdir": "/tmp"}
        ctx.context = {"env": "prod", "hostname": "web-1"}
        ctx.secret_values = []
        payload = json.dumps({
            "instance_id": {"value": "i-123", "sensitive": False},
            "password": {"value": "topsecret99", "sensitive": True},
        })
        engine = TerraformEngine()
        with mock.patch("apps.task.engines.terraform.CommandRunner") as runner_cls:
            runner_cls.return_value.capture.return_value.output = payload
            self.assertEqual(engine.collect_outputs(ctx), {"instance_id": "i-123"})
            self.assertFalse(runner_cls.return_value.capture.call_args.kwargs["log_output"])
        self.assertEqual(engine._state_key(ctx), "vms/prod/web-1.tfstate")
        ctx.context = {"env": "..", "hostname": "web"}
        with self.assertRaises(EngineError):
            engine._state_key(ctx)


class FlowGraphTests(TestCase):
    def setUp(self):
        self.project = TaskProject.objects.create(name="fg")
        self.repo = TaskRepository.objects.create(
            project=self.project, name="repo", git_url="https://example.com/r.git")
        self.template = TaskTemplate.objects.create(
            project=self.project, name="t1", engine="terraform", repository=self.repo,
            entrypoint=".",
            output_schema=[{"name": "ip", "type": "string", "required": True}])

    def test_dag_validation_rejects_cycles_and_missing_end_paths(self):
        cyclic = graph_of(
            [node("start", "start"), node("a", "task", {"template_id": self.template.id}),
             node("b", "task", {"template_id": self.template.id}), node("end", "end")],
            [edge("start", "a"), edge("a", "b"), edge("b", "a"), edge("b", "end")])
        result = validate_flow_graph(cyclic, strict=True, check_templates=True)
        self.assertFalse(result["valid"])
        self.assertIn("cycle", {e["code"] for e in result["errors"]})

        orphan = graph_of(
            [node("start", "start"), node("a", "task", {"template_id": self.template.id}),
             node("end", "end")],
            [edge("start", "end")])
        result = validate_flow_graph(orphan, strict=True, check_templates=True)
        self.assertIn("cannot_reach_end", {e["code"] for e in result["errors"]})

    def test_data_reference_must_be_ancestor_and_declared_output(self):
        base_nodes = [
            node("start", "start"),
            node("a", "task", {"template_id": self.template.id}),
            node("b", "task", {
                "template_id": self.template.id,
                "inputs": {"ip": {"from": "nodes.a.outputs.ip"}},
            }),
            node("end", "end"),
        ]
        parallel = graph_of(base_nodes, [
            edge("start", "a"), edge("start", "b"),
            edge("a", "end"), edge("b", "end"),
        ])
        result = validate_flow_graph(parallel, strict=True, check_templates=True)
        self.assertIn("ref_not_ancestor", {e["code"] for e in result["errors"]})

        sequential = graph_of(base_nodes, [
            edge("start", "a"), edge("a", "b"), edge("b", "end"),
        ])
        result = validate_flow_graph(sequential, strict=True, check_templates=True)
        self.assertTrue(result["valid"], result["errors"])

        bad_key = copy.deepcopy(sequential)
        bad_key["nodes"][2]["data"]["inputs"]["ip"]["from"] = "nodes.a.outputs.nope"
        result = validate_flow_graph(bad_key, strict=True, check_templates=True)
        self.assertIn("ref_output_undeclared", {e["code"] for e in result["errors"]})

    def test_condition_branch_rules(self):
        nodes = [
            node("start", "start"),
            node("cond", "condition", {
                "branches": [{"target": "a", "when": {"field": "inputs.env", "op": "eq", "value": "prod"}}],
            }),
            node("a", "task", {"template_id": self.template.id}),
            node("b", "task", {"template_id": self.template.id}),
            node("end", "end"),
        ]
        edges = [edge("start", "cond"), edge("cond", "a"), edge("cond", "b"), edge("a", "end"), edge("b", "end")]
        result = validate_flow_graph(graph_of(nodes, edges), strict=True, check_templates=True)
        self.assertIn("branch_default", {e["code"] for e in result["errors"]})

        nodes[1]["data"]["branches"].append({"target": "b", "default": True})
        result = validate_flow_graph(
            graph_of(nodes, edges), [{"name": "env", "type": "string"}], strict=True, check_templates=True)
        self.assertTrue(result["valid"], result["errors"])

    def test_bindings_preserve_types_and_optional_omits(self):
        context = {"inputs": {"count": 3, "flag": True}, "nodes": {"a": {"outputs": {"ip": "10.0.0.1"}}}}
        value = render_binding({
            "n": {"from": "inputs.count"},
            "b": {"from": "inputs.flag"},
            "ip": {"template": "{{ nodes.a.outputs.ip }}:9100"},
            "project": {"from": "ticket.missing", "optional": True},
            "literal_dict": {"literal": {"from": "keep-me"}},
        }, context)
        self.assertEqual(value, {
            "n": 3, "b": True, "ip": "10.0.0.1:9100", "literal_dict": {"from": "keep-me"},
        })
        params = render_params_mapping({"from": {"literal": "variable-named-from"}}, context)
        self.assertEqual(params, {"from": "variable-named-from"})


class FlowRuntimeTests(TestCase):
    def setUp(self):
        ensure_pools()
        self.user = User.objects.create_user(
            username="flow-admin", password="pass", is_staff=True, is_superuser=True)
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.project = TaskProject.objects.create(name="flow-proj")
        self.repo = TaskRepository.objects.create(
            project=self.project, name="repo", git_url="https://example.com/flow.git")
        self.t1 = self._template("创建服务器", outputs=[
            {"name": "ip", "type": "string", "required": True},
            {"name": "instance_id", "type": "string"},
        ])
        self.t2 = self._template("注册")
        self.t3 = self._template("监控")
        self.t4 = self._template("通知")
        self.flow_seq = 0

    def _template(self, name, outputs=None, engine="terraform"):
        return TaskTemplate.objects.create(
            project=self.project, name=name, engine=engine, repository=self.repo,
            entrypoint=".", output_schema=outputs or [],
            variable_schema=[{"name": "value", "type": "string"}, {"name": "count", "type": "number"}])

    def _flow(self, graph, input_schema=None, output_schema=None, **kwargs):
        self.flow_seq += 1
        flow = TaskFlow.objects.create(
            project=self.project, code=f"f_{self.flow_seq}", name=f"流程{self.flow_seq}",
            graph=graph, input_schema=input_schema or [], output_schema=output_schema or {},
            **kwargs)
        response = self.client.post(
            f"/api/task/flows/{flow.pk}/publish/", {"description": "test"}, format="json")
        self.assertEqual(response.status_code, 201, response.json())
        flow.refresh_from_db()
        return flow

    def _nodes_by_key(self, flow_run):
        return {n.node_id: n for n in flow_run.nodes.all()}

    def _children(self, flow_run):
        return list(TaskRun.objects.filter(flow_node_run__flow_run=flow_run).order_by("id"))

    def _finish_node(self, flow_run, node_key, status="success", outputs=None, error=""):
        flow_run.refresh_from_db()
        nodes = {n.node_id: n for n in TaskFlowNodeRun.objects.filter(flow_run=flow_run)}
        node = nodes[node_key]
        child = TaskRun.objects.get(flow_node_run=node, flow_attempt=node.attempt)
        if child.status == "queued":
            TaskRun.objects.filter(pk=child.pk, status="queued").update(status="running")
        queue.finish_run(child.id, status, summary={"outputs": outputs or {}}, error=error)
        flow_engine.advance_flow(flow_run.id)
        flow_run.refresh_from_db()
        return TaskRun.objects.get(pk=child.id)

    def test_serial_chain_with_output_mapping(self):
        graph = graph_of([
            node("start", "start"),
            node("create", "task", {
                "template_id": self.t1.id,
                "inputs": {
                    "value": {"template": "host-{{ inputs.name }}"},
                    "count": {"from": "inputs.num"},
                },
            }),
            node("register", "task", {
                "template_id": self.t2.id,
                "inputs": {
                    "value": {"from": "nodes.create.outputs.ip"},
                },
            }),
            node("monitor", "task", {
                "template_id": self.t3.id,
                "inputs": {"value": {"from": "nodes.register.outputs.ip"}},
            }),
            node("notify", "task", {
                "template_id": self.t4.id,
                "inputs": {"value": {"template": "{{ nodes.register.outputs.ip }} ok"}},
                "on_failure": "continue",
            }),
            node("end", "end"),
        ], [
            edge("start", "create"), edge("create", "register"),
            edge("register", "monitor"), edge("monitor", "notify"),
            edge("notify", "end"),
        ])
        flow = self._flow(
            graph,
            input_schema=[
                {"name": "name", "type": "string", "required": True},
                {"name": "num", "type": "number", "default": 2},
            ],
            output_schema={"server_ip": {"from": "nodes.create.outputs.ip"}})
        fr = flow_engine.start_flow(flow, inputs={"name": "web"}, user=self.user)
        self.assertEqual(fr.status, "running")
        nodes = self._nodes_by_key(fr)
        self.assertEqual(nodes["create"].status, "queued")
        self.assertEqual(nodes["register"].status, "pending")
        self.assertEqual(len(self._children(fr)), 1)
        create_child = self._children(fr)[0]
        self.assertEqual(create_child.trigger_type, "flow")
        self.assertEqual(create_child.inputs, {"value": "host-web", "count": 2})

        self._finish_node(fr, "create", outputs={"ip": "10.0.0.8", "instance_id": "i-1"})
        nodes = self._nodes_by_key(fr)
        self.assertEqual(nodes["register"].status, "queued")
        self.assertEqual(nodes["register"].resolved_inputs, {"value": "10.0.0.8"})
        self.assertEqual(nodes["monitor"].status, "pending")

        self._finish_node(fr, "register", outputs={"ip": "10.0.0.8"})
        self._finish_node(fr, "monitor", outputs={"ok": True})
        self._finish_node(fr, "notify", outputs={"sent": 1})
        self.assertEqual(fr.status, "success", fr.error)
        self.assertEqual(fr.outputs, {"server_ip": "10.0.0.8"})
        self.assertIsNotNone(fr.finished_at)

    def _parallel_graph(self, a_failure="stop"):
        return graph_of([
            node("start", "start"),
            node("create", "task", {"template_id": self.t1.id}),
            node("a", "task", {"template_id": self.t2.id, "on_failure": a_failure}),
            node("b", "task", {"template_id": self.t3.id}),
            node("join", "task", {"template_id": self.t4.id}),
            node("end", "end"),
        ], [
            edge("start", "create"), edge("create", "a"), edge("create", "b"),
            edge("a", "join"), edge("b", "join"), edge("join", "end"),
        ])

    def test_parallel_join_waits_all_and_runs_once(self):
        flow = self._flow(self._parallel_graph())
        fr = flow_engine.start_flow(flow, user=self.user)
        self._finish_node(fr, "create", outputs={"ip": "1"})
        nodes = self._nodes_by_key(fr)
        self.assertEqual(nodes["a"].status, "queued")
        self.assertEqual(nodes["b"].status, "queued")
        self.assertEqual(nodes["join"].status, "pending")

        self._finish_node(fr, "b")
        nodes = self._nodes_by_key(fr)
        self.assertEqual(nodes["b"].status, "success")
        self.assertEqual(nodes["join"].status, "pending")
        self.assertEqual(TaskRun.objects.filter(flow_node_run=nodes["join"]).count(), 0)

        self._finish_node(fr, "a")
        self.assertEqual(self._nodes_by_key(fr)["join"].status, "queued")
        self.assertEqual(TaskRun.objects.filter(flow_node_run=self._nodes_by_key(fr)["join"]).count(), 1)
        self._finish_node(fr, "join")
        self.assertEqual(fr.status, "success")

    def test_parallel_max_nodes_limit(self):
        nodes = [node("start", "start")]
        edges = []
        for i in range(4):
            nid = f"p{i}"
            nodes.append(node(nid, "task", {"template_id": self.t1.id}))
            edges += [edge("start", nid), edge(nid, "end")]
        nodes.append(node("end", "end"))
        flow = self._flow(graph_of(nodes, edges), max_parallel_nodes=2)
        fr = flow_engine.start_flow(flow, user=self.user)
        active_keys = [
            n.node_id for n in fr.nodes.all() if n.status in ("queued", "running")]
        self.assertEqual(len(active_keys), 2)
        self._finish_node(fr, active_keys[0])
        active_keys = [
            n.node_id for n in fr.nodes.all() if n.status in ("queued", "running")]
        self.assertEqual(len(active_keys), 2)

    def _condition_graph(self):
        return graph_of([
            node("start", "start"),
            node("cond", "condition", {
                "branches": [
                    {"target": "prod_task", "when": {"field": "inputs.env", "op": "eq", "value": "prod"}},
                    {"target": "dev_task", "default": True},
                ],
            }),
            node("prod_task", "task", {"template_id": self.t1.id}),
            node("dev_task", "task", {"template_id": self.t2.id}),
            node("other", "task", {"template_id": self.t3.id}),
            node("join", "task", {"template_id": self.t4.id}),
            node("end", "end"),
        ], [
            edge("start", "cond"), edge("start", "other"),
            edge("cond", "prod_task"), edge("cond", "dev_task"),
            edge("prod_task", "join"), edge("dev_task", "join"),
            edge("other", "join"), edge("join", "end"),
        ])

    def test_condition_skip_does_not_block_join_with_independent_branch(self):
        flow = self._flow(
            self._condition_graph(),
            input_schema=[{"name": "env", "type": "string", "required": True}])
        fr = flow_engine.start_flow(flow, inputs={"env": "dev"}, user=self.user)
        nodes = self._nodes_by_key(fr)
        self.assertEqual(nodes["dev_task"].status, "queued")
        self.assertEqual(nodes["prod_task"].status, "skipped")
        self.assertEqual(nodes["other"].status, "queued")
        self.assertEqual(nodes["join"].status, "pending")

        self._finish_node(fr, "dev_task")
        self.assertEqual(self._nodes_by_key(fr)["join"].status, "pending")
        self._finish_node(fr, "other")
        self.assertEqual(self._nodes_by_key(fr)["join"].status, "queued")
        self._finish_node(fr, "join")
        self.assertEqual(fr.status, "success")

    def test_retry_attempts_and_retry_of_chain(self):
        g = graph_of([
            node("start", "start"),
            node("a", "task", {
                "template_id": self.t1.id, "on_failure": "stop",
                "retry": {"max_attempts": 3, "interval_seconds": 0},
            }),
            node("end", "end"),
        ], [edge("start", "a"), edge("a", "end")])
        flow = self._flow(g)
        fr = flow_engine.start_flow(flow, user=self.user)
        self._finish_node(fr, "a", status="failed", error="boom1")
        node_a = self._nodes_by_key(fr)["a"]
        self.assertEqual(node_a.status, "queued")
        self.assertEqual(node_a.attempt, 2)
        runs = list(node_a.task_runs.order_by("flow_attempt"))
        self.assertEqual(len(runs), 2)
        self.assertEqual(runs[1].retry_of_id, runs[0].id)

        self._finish_node(fr, "a", status="failed", error="boom2")
        self.assertEqual(self._nodes_by_key(fr)["a"].attempt, 3)
        self._finish_node(fr, "a", status="success")
        fr.refresh_from_db()
        self.assertEqual(fr.status, "success")
        self.assertEqual(self._nodes_by_key(fr)["a"].error, "")

    def test_retry_exhausted_stop_and_continue_partial_success(self):
        g_stop = graph_of([
            node("start", "start"),
            node("a", "task", {"template_id": self.t1.id, "retry": {"max_attempts": 2, "interval_seconds": 0}}),
            node("b", "task", {"template_id": self.t2.id}),
            node("end", "end"),
        ], [edge("start", "a"), edge("a", "b"), edge("b", "end")])
        fr = flow_engine.start_flow(self._flow(g_stop), user=self.user)
        self._finish_node(fr, "a", status="failed", error="e1")
        self._finish_node(fr, "a", status="failed", error="e2")
        self.assertEqual(fr.status, "failed")
        self.assertEqual(self._nodes_by_key(fr)["b"].status, "skipped")

        g_cont = graph_of([
            node("start", "start"),
            node("a", "task", {"template_id": self.t1.id, "on_failure": "continue"}),
            node("b", "task", {
                "template_id": self.t2.id,
                "inputs": {"value": {"from": "nodes.a.status"}},
            }),
            node("end", "end"),
        ], [edge("start", "a"), edge("a", "b"), edge("b", "end")])
        fr = flow_engine.start_flow(self._flow(g_cont), user=self.user)
        self._finish_node(fr, "a", status="failed", error="ignored")
        self.assertEqual(self._nodes_by_key(fr)["b"].resolved_inputs, {"value": "failed"})
        self._finish_node(fr, "b")
        self.assertEqual(fr.status, "partial_success")

    def test_failure_stop_waits_inflight_parallel_sibling(self):
        fr = flow_engine.start_flow(self._flow(self._parallel_graph()), user=self.user)
        self._finish_node(fr, "create")
        self._finish_node(fr, "a", status="failed", error="a failed")
        fr.refresh_from_db()
        self.assertEqual(fr.status, "running")
        self.assertEqual(fr.stop_reason, "failed")
        self.assertEqual(self._nodes_by_key(fr)["b"].status, "queued")
        self.assertEqual(self._nodes_by_key(fr)["join"].status, "skipped")
        self._finish_node(fr, "b")
        self.assertEqual(fr.status, "failed")

    def test_cancel_waits_child_and_preserves_child_late_success(self):
        g = graph_of([
            node("start", "start"),
            node("a", "task", {"template_id": self.t1.id}),
            node("b", "task", {"template_id": self.t2.id}),
            node("end", "end"),
        ], [edge("start", "a"), edge("a", "b"), edge("b", "end")])
        fr = flow_engine.start_flow(self._flow(g), user=self.user)
        child = self._children(fr)[0]
        TaskRun.objects.filter(pk=child.pk).update(
            status="running", worker_id="w1",
            lease_expires_at=timezone.now() + timedelta(minutes=5))

        fr = flow_engine.request_cancel_flow(fr.pk)
        self.assertEqual(fr.status, "running")
        self.assertEqual(fr.stop_reason, "cancel")
        child.refresh_from_db()
        self.assertTrue(child.cancel_requested)
        self.assertEqual(child.status, "running")

        queue.finish_run(child.id, "success", summary={"outputs": {"ip": "done"}})
        flow_engine.advance_flow(fr.id)
        fr.refresh_from_db()
        self.assertEqual(self._nodes_by_key(fr)["a"].status, "success")
        self.assertEqual(fr.status, "canceled")
        self.assertEqual(self._nodes_by_key(fr)["b"].status, "canceled")

    def test_flow_timeout_stops_new_dispatch(self):
        g = graph_of([
            node("start", "start"),
            node("a", "task", {"template_id": self.t1.id}),
            node("b", "task", {"template_id": self.t2.id}),
            node("end", "end"),
        ], [edge("start", "a"), edge("a", "b"), edge("b", "end")])
        fr = flow_engine.start_flow(self._flow(g), user=self.user)
        child = self._children(fr)[0]
        TaskRun.objects.filter(pk=child.pk).update(
            status="running", worker_id="w1",
            lease_expires_at=timezone.now() + timedelta(minutes=5))
        TaskFlowRun.objects.filter(pk=fr.pk).update(
            deadline_at=timezone.now() - timedelta(seconds=1))
        flow_engine.advance_flow(fr.pk)
        fr.refresh_from_db()
        self.assertEqual(fr.stop_reason, "timeout")
        self.assertEqual(self._nodes_by_key(fr)["b"].status, "skipped")
        queue.finish_run(child.id, "canceled")
        flow_engine.advance_flow(fr.id)
        fr.refresh_from_db()
        self.assertEqual(fr.status, "timeout")

    def test_resume_reuses_successful_branches_and_retries_failed_branch(self):
        g = graph_of([
            node("start", "start"),
            node("a", "task", {"template_id": self.t1.id}),
            node("s", "task", {"template_id": self.t2.id}),
            node("b", "task", {"template_id": self.t3.id}),
            node("end", "end"),
        ], [
            edge("start", "a"), edge("start", "s"), edge("a", "b"),
            edge("b", "end"), edge("s", "end"),
        ])
        fr = flow_engine.start_flow(self._flow(g), user=self.user)
        self._finish_node(fr, "a", outputs={"ip": "10.0.0.1"})
        self._finish_node(fr, "s", outputs={"done": True})
        self._finish_node(fr, "b", status="failed", error="fail")
        self.assertEqual(fr.status, "failed")

        old_children = len(self._children(fr))
        resumed = flow_engine.resume_flow_run(fr, user=self.user)
        self.assertEqual(resumed.retry_of_id, fr.pk)
        self.assertNotEqual(resumed.id, fr.id)
        new_nodes = self._nodes_by_key(resumed)
        self.assertEqual(new_nodes["a"].status, "success")
        self.assertEqual(new_nodes["s"].status, "success")
        self.assertEqual(new_nodes["a"].reused_from_id, self._nodes_by_key(fr)["a"].id)
        self.assertEqual(new_nodes["b"].status, "queued")
        self.assertEqual(len(self._children(resumed)), 1)

        self._finish_node(resumed, "b")
        self.assertEqual(resumed.status, "success")
        self.assertEqual(TaskRun.objects.filter(flow_node_run__flow_run=fr).count(), old_children)
        fr.refresh_from_db()
        self.assertEqual(fr.status, "failed")

    def test_idempotency_and_overlap_policies(self):
        flow = self._flow(self._parallel_graph(), overlap_policy="skip")
        first = flow_engine.start_flow(
            flow, user=self.user, idempotency_key="req-1")
        again = flow_engine.start_flow(
            flow, user=self.user, idempotency_key="req-1")
        self.assertEqual(first.id, again.id)
        self.assertEqual(TaskFlowRun.objects.filter(flow=flow).count(), 1)
        with self.assertRaises(VariableError):
            flow_engine.start_flow(
                flow, user=self.user, overlap_policy="skip", idempotency_key="req-2")

        queue_flow = self._flow(
            graph_of([
                node("start", "start"),
                node("a", "task", {"template_id": self.t1.id}),
                node("end", "end"),
            ], [edge("start", "a"), edge("a", "end")]),
            overlap_policy="queue")
        r1 = flow_engine.start_flow(queue_flow, user=self.user)
        r2 = flow_engine.start_flow(queue_flow, user=self.user)
        self.assertEqual(r1.status, "running")
        self.assertEqual(r2.status, "queued")
        self.assertEqual(len(self._children(r2)), 0)
        flow_engine.request_cancel_flow(r1.pk)
        flow_engine.process_due()
        r1.refresh_from_db()
        r2.refresh_from_db()
        self.assertEqual(r1.status, "canceled")
        self.assertEqual(r2.status, "running")
        self.assertEqual(len(self._children(r2)), 1)

    def test_dynamic_concurrency_key_and_timeout_override_persisted(self):
        self.t1.concurrency_key = "tf:{{ value }}"
        self.t1.save(update_fields=["concurrency_key"])
        run = queue.create_run(
            self.t1, inputs={"value": "alpha"}, concurrency_key="flow:{{ id }}".replace("{{ id }}", "9"),
            timeout_seconds=123)
        self.assertEqual(run.concurrency_key, "flow:9")
        self.assertEqual(run.timeout_seconds, 123)
        run2 = queue.create_run(self.t1, inputs={"value": "beta"})
        self.assertEqual(run2.concurrency_key, "tf:beta")

    def test_ansible_target_hosts_binding_validated_against_cmdb(self):
        model = AssetModel.objects.create(code="vm", name="虚拟机")
        value_field = ModelField.objects.create(
            model=model, code="hostname", name="标识", field_type="char", unique_in_model=True)
        name_field = ModelField.objects.create(model=model, code="name", name="名称", field_type="char")
        ModelField.objects.create(model=model, code="ip", name="IP", field_type="char")
        model.display_field = name_field
        model.save(update_fields=["display_field"])
        ModelSubscription.objects.create(model=model, user=self.user)
        inst = AssetInstance.objects.create(model=model)
        InstanceValue.objects.create(instance=inst, field=value_field, value="vm-new")
        InstanceValue.objects.create(instance=inst, field=name_field, value="VM New")

        ansible_tpl = self._template("ansible", engine="ansible")
        ansible_tpl.output_schema = []
        ansible_tpl.save(update_fields=["output_schema"])
        source_tpl = self._template("source")
        source_tpl.output_schema = [{"name": "target_name", "type": "string"}]
        source_tpl.save(update_fields=["output_schema"])
        g = graph_of([
            node("start", "start"),
            node("reg", "task", {"template_id": source_tpl.id}),
            node("init", "task", {
                "template_id": ansible_tpl.id,
                "target_hosts": [{
                    "resource": "vm",
                    "value": {"from": "nodes.reg.outputs.target_name"},
                    "label": "VM",
                }],
            }),
            node("end", "end"),
        ], [edge("start", "reg"), edge("reg", "init"), edge("init", "end")])
        fr = flow_engine.start_flow(self._flow(g), user=self.user)
        self._finish_node(fr, "reg", outputs={"target_name": "vm-new"})
        self.assertEqual(self._nodes_by_key(fr)["init"].status, "queued")
        self.assertEqual(self._nodes_by_key(fr)["init"].resolved_targets[0]["value"], "vm-new")

        # 上游返回不存在的主机标识后校验失败，走失败节点而不建出错误子任务
        fr2 = flow_engine.start_flow(self._flow(g), user=self.user)
        self._finish_node(fr2, "reg", outputs={"target_name": "missing-vm"})
        self.assertEqual(fr2.status, "failed")
        self.assertEqual(self._nodes_by_key(fr2)["init"].status, "failed")
        self.assertIn("不存在", self._nodes_by_key(fr2)["init"].error)

    def test_on_commit_finishes_node_and_unique_attempt_constraint(self):
        g = graph_of([
            node("start", "start"),
            node("a", "task", {"template_id": self.t1.id}),
            node("end", "end"),
        ], [edge("start", "a"), edge("a", "end")])
        fr = flow_engine.start_flow(self._flow(g), user=self.user)
        child = self._children(fr)[0]
        TaskRun.objects.filter(pk=child.pk).update(status="running")
        with self.captureOnCommitCallbacks(execute=True):
            queue.finish_run(child.id, "success")
        fr.refresh_from_db()
        self.assertEqual(fr.status, "success")

        node_a = self._nodes_by_key(fr)["a"]
        with self.assertRaises(Exception):
            with transaction.atomic():
                TaskRun.objects.create(
                    pool_id="default", template=self.t1, template_name=self.t1.name,
                    engine=self.t1.engine, flow_node_run=node_a, flow_attempt=node_a.attempt)

    def test_flow_schedule_and_run_now(self):
        g = graph_of([
            node("start", "start"),
            node("a", "task", {"template_id": self.t1.id}),
            node("end", "end"),
        ], [edge("start", "a"), edge("a", "end")])
        flow = self._flow(g)
        now = timezone.now()
        schedule = TaskSchedule.objects.create(
            flow=flow, name="flow cron", cron="* * * * *", timezone="UTC", overlap_policy="parallel",
            input_overrides={}, created_by=self.user, next_run_at=now - timedelta(minutes=1))
        from apps.task.services.schedule import process_due
        created = process_due(now=now)
        self.assertEqual(len(created), 1)
        fr = TaskFlowRun.objects.get(pk=created[0])
        self.assertEqual(fr.trigger_type, "schedule")
        self.assertEqual(fr.flow_version_id, flow.published_version_id)
        schedule.refresh_from_db()
        self.assertIsNotNone(schedule.next_run_at)

        response = self.client.post(f"/api/task/schedules/{schedule.id}/run_now/", {}, format="json")
        self.assertEqual(response.status_code, 202, response.json())
        self.assertEqual(response.json()["data"]["flow"], flow.id)

    def test_rest_publish_validate_run_and_template_delete_guard(self):
        g = graph_of([
            node("start", "start"),
            node("a", "task", {"template_id": self.t1.id}),
            node("end", "end"),
        ], [edge("start", "a"), edge("a", "end")])
        response = self.client.post("/api/task/flows/", {
            "project": self.project.id, "name": "API 流程", "code": "api_flow",
            "graph": g, "input_schema": [],
        }, format="json")
        self.assertEqual(response.status_code, 201, response.json())
        flow_id = response.json()["data"]["id"]

        run_resp = self.client.post(f"/api/task/flows/{flow_id}/run/", {"inputs": {}}, format="json")
        self.assertEqual(run_resp.status_code, 400)
        self.assertIn("尚未发布", run_resp.json()["message"])

        pub = self.client.post(f"/api/task/flows/{flow_id}/publish/", {}, format="json")
        self.assertEqual(pub.status_code, 201, pub.json())
        version_id = pub.json()["data"]["id"]

        run_resp = self.client.post(f"/api/task/flows/{flow_id}/run/", {
            "inputs": {}, "version_id": version_id, "idempotency_key": "api-idem-1",
        }, format="json")
        self.assertEqual(run_resp.status_code, 202, run_resp.json())
        run_id = run_resp.json()["data"]["id"]
        self.assertIn("graph", run_resp.json()["data"])
        self.assertEqual(len(run_resp.json()["data"]["nodes"]), 3)

        detail = self.client.get(f"/api/task/flow-runs/{run_id}/")
        self.assertEqual(detail.status_code, 200)
        versions = self.client.get(f"/api/task/flows/{flow_id}/versions/")
        self.assertEqual(versions.json()["data"][0]["version"], 1)

        validated = self.client.post(f"/api/task/flows/{flow_id}/validate/", {}, format="json")
        self.assertEqual(validated.status_code, 200)
        self.assertTrue(validated.json()["data"]["valid"])
        viewer = User.objects.create_user(username="flow-viewer", password="pass")
        self.client.force_authenticate(user=viewer)
        self.assertEqual(
            self.client.post(f"/api/task/flows/{flow_id}/validate/", {}, format="json").status_code,
            200)
        self.client.force_authenticate(user=self.user)
        restored = self.client.post(
            f"/api/task/flows/{flow_id}/restore_version/",
            {"version_id": version_id}, format="json")
        self.assertEqual(restored.status_code, 200, restored.json())
        self.assertEqual(len(restored.json()["data"]["graph"]["nodes"]), 3)

        child_id = TaskRun.objects.get(flow_node_run__flow_run_id=run_id).id
        retry_child = self.client.post(f"/api/task/runs/{child_id}/retry/", {}, format="json")
        self.assertEqual(retry_child.status_code, 400)

        delete_tpl = self.client.delete(f"/api/task/templates/{self.t1.id}/")
        self.assertEqual(delete_tpl.status_code, 400)
        self.assertIn("任务流", delete_tpl.json()["message"])

        cancel = self.client.post(f"/api/task/flow-runs/{run_id}/cancel/", {}, format="json")
        self.assertEqual(cancel.status_code, 200)
        self.assertEqual(cancel.json()["data"]["status"], "canceled")


class FlowAdvanceIdempotencyTests(TestCase):
    def test_repeated_advance_does_not_duplicate_inflight_attempt(self):
        ensure_pools()
        user = User.objects.create_user(username="race", is_superuser=True, is_staff=True)
        project = TaskProject.objects.create(name="race-p")
        repo = TaskRepository.objects.create(
            project=project, name="r", git_url="https://example.com/r.git")
        template = TaskTemplate.objects.create(
            project=project, name="t", engine="terraform", repository=repo, entrypoint=".")
        g = graph_of([
            node("start", "start"), node("a", "task", {"template_id": template.id}),
            node("end", "end"),
        ], [edge("start", "a"), edge("a", "end")])
        flow = TaskFlow.objects.create(
            project=project, code="race_flow", name="race_flow", graph=g)
        version = TaskFlowVersion.objects.create(
            flow=flow, version=1, graph=g)
        TaskFlow.objects.filter(pk=flow.pk).update(published_version=version)
        flow.refresh_from_db()
        fr = flow_engine.start_flow(flow, user=user)
        for _ in range(5):
            flow_engine.advance_flow(fr.pk)
            flow_engine.process_due()
        node_a = fr.nodes.get(node_id="a")
        self.assertEqual(node_a.attempt, 1)
        self.assertEqual(TaskRun.objects.filter(flow_node_run_id=node_a.pk).count(), 1)

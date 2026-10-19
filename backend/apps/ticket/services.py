"""工单流程引擎：结构校验、审批人解析、创建/流转/通知。

流程图结构（vue-flow 序列化）：
  nodes: [{id, type: start|approval|cc|end, position: {x, y},
           data: {label, assigneeType: user|role, assignees: [int]}}]
  edges: [{id, source, target}]
工单提交时快照 structure，流转一律按快照执行，流程定义后续变更
不影响在途工单。start/approval/cc 节点沿唯一出边前进，cc 节点
记录抄送后自动进入下一节点。
"""

import logging
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.users.models import User

from .models import Ticket, TicketFlowRecord, TicketNotification

logger = logging.getLogger(__name__)

NODE_TYPES = {"start", "approval", "cc", "end"}

ASSIGNEE_TYPES = {"user", "role"}


class TicketError(Exception):
    """工单操作失败，message 可直接展示，status 为建议的 HTTP 状态码。"""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def display_name(user):
    """显示名：优先昵称，否则用户名。"""
    if user is None:
        return ""
    return user.nickname or user.username


def validate_structure(structure):
    """校验流程结构，返回错误信息列表（空列表为通过）。"""
    if not isinstance(structure, dict):
        return ["structure 应为对象 {nodes: [], edges: []}"]
    nodes = structure.get("nodes")
    edges = structure.get("edges")
    if not isinstance(nodes, list) or not isinstance(edges, list):
        return ["structure 应为对象 {nodes: [], edges: []}"]

    errors = []
    node_map = {}
    for i, node in enumerate(nodes):
        if not isinstance(node, dict):
            errors.append(f"第 {i + 1} 个节点应为对象")
            continue
        nid = node.get("id")
        ntype = node.get("type")
        if not nid:
            errors.append(f"第 {i + 1} 个节点缺少 id")
            continue
        if nid in node_map:
            errors.append(f"节点 id 重复: {nid}")
        if ntype not in NODE_TYPES:
            errors.append(f"节点 {nid} 类型非法: {ntype}"
                          f"（须为 start/approval/cc/end）")
        node_map[nid] = node
        if ntype == "approval":
            data = node.get("data") or {}
            label = data.get("label") or nid
            if data.get("assigneeType") not in ASSIGNEE_TYPES:
                errors.append(f"审批节点「{label}」assigneeType 应为 user/role")
            if not data.get("assignees"):
                errors.append(f"审批节点「{label}」未配置审批人")

    starts = [n for n in node_map.values() if n.get("type") == "start"]
    ends = [n for n in node_map.values() if n.get("type") == "end"]
    if len(starts) != 1:
        errors.append(f"流程必须有且仅有 1 个 start 节点，实际 {len(starts)} 个")
    if len(ends) != 1:
        errors.append(f"流程必须有且仅有 1 个 end 节点，实际 {len(ends)} 个")

    adj = {nid: [] for nid in node_map}
    rev = {nid: [] for nid in node_map}
    for edge in edges:
        if not isinstance(edge, dict):
            errors.append("边应为对象 {id, source, target}")
            continue
        s, t = edge.get("source"), edge.get("target")
        if s not in node_map or t not in node_map:
            errors.append(f"边 {edge.get('id') or ''} 引用了不存在的节点"
                          f"（{s} -> {t}）")
            continue
        adj[s].append(t)
        rev[t].append(s)

    for node in starts:
        if rev[node["id"]]:
            errors.append("start 节点不能有入边")
    for node in ends:
        if adj[node["id"]]:
            errors.append("end 节点不能有出边")

    if starts and not errors:
        reachable = _walk(adj, starts[0]["id"])
        orphans = [nid for nid in node_map if nid not in reachable]
        if orphans:
            errors.append("存在 start 不可达的孤立节点: " + ", ".join(orphans))
    if ends and not errors:
        can_finish = _walk(rev, ends[0]["id"])
        dead = [nid for nid in node_map if nid not in can_finish]
        if dead:
            errors.append("存在无法到达 end 的节点: " + ", ".join(dead))
    return errors


def _walk(adj, start_id):
    """从 start_id 沿邻接表遍历，返回可达节点 id 集合。"""
    seen = set()
    stack = [start_id]
    while stack:
        cur = stack.pop()
        if cur in seen:
            continue
        seen.add(cur)
        stack.extend(adj.get(cur, []))
    return seen


def resolve_assignees(node):
    """解析节点审批人：user 取用户 id 列表，role 取角色下所有成员（去重）。"""
    data = node.get("data") or {}
    ids = data.get("assignees") or []
    if data.get("assigneeType") == "role":
        return User.objects.filter(roles__id__in=ids, is_active=True).distinct()
    return User.objects.filter(id__in=ids, is_active=True)


def _nodes_of(snapshot):
    return {n["id"]: n for n in (snapshot or {}).get("nodes") or []
            if isinstance(n, dict) and n.get("id")}


def _next_node(snapshot, node_id):
    """取节点的唯一出边目标；出边数量不为 1 时报错。"""
    nodes = _nodes_of(snapshot)
    outs = [e["target"] for e in (snapshot or {}).get("edges") or []
            if isinstance(e, dict) and e.get("source") == node_id
            and e.get("target") in nodes]
    if len(outs) != 1:
        raise TicketError(
            f"流程节点 {node_id} 的出边数量应为 1，实际 {len(outs)} 条")
    return nodes[outs[0]]


def _next_sn():
    """生成工单号：TK + 日期 + 4 位当日序号（配合唯一约束重试防并发）。"""
    prefix = f"TK{timezone.localdate():%Y%m%d}-"
    last = (Ticket.objects.filter(sn__startswith=prefix)
            .order_by("-sn").values_list("sn", flat=True).first())
    seq = int(last.rsplit("-", 1)[1]) + 1 if last else 1
    return f"{prefix}{seq:04d}"


def create_ticket(creator, *, process, title, priority=Ticket.Priority.NORMAL,
                  form_data=None):
    """创建工单：校验流程与必填字段 → 快照流程 → 进入首个节点 → 提交记录。"""
    form_data = form_data or {}
    if not isinstance(form_data, dict):
        raise TicketError("form_data 应为对象")
    if not process.is_active:
        raise TicketError(f"流程「{process.name}」已停用，无法提交工单")
    errors = validate_structure(process.structure)
    if errors:
        raise TicketError("流程定义非法，无法提交：" + "；".join(errors))
    for field in process.form_fields or []:
        if not isinstance(field, dict) or not field.get("required"):
            continue
        value = form_data.get(field.get("key"))
        if value is None or (isinstance(value, str) and not value.strip()):
            label = field.get("label") or field.get("key")
            raise TicketError(f"缺少必填字段: {label}")

    start = next(n for n in process.structure["nodes"]
                 if isinstance(n, dict) and n.get("type") == "start")
    for _attempt in range(5):
        try:
            with transaction.atomic():
                ticket = Ticket(
                    sn=_next_sn(),
                    title=title,
                    category=process.category,
                    process=process,
                    process_name=process.name,
                    process_version=process.version,
                    form_schema=process.form_fields or [],
                    form_data=form_data,
                    flow_snapshot=process.structure,
                    priority=priority,
                    creator=creator,
                )
                ticket.save()
                _enter_node(ticket, _next_node(ticket.flow_snapshot,
                                               start["id"]))
                TicketFlowRecord.objects.create(
                    ticket=ticket,
                    node_id=start["id"],
                    node_name=(start.get("data") or {}).get("label") or "提交",
                    action=TicketFlowRecord.Action.SUBMIT,
                    operator=creator,
                    operator_name=display_name(creator),
                )
                return ticket
        except IntegrityError:
            # 工单号并发冲突，重试
            continue
    raise TicketError("工单号生成失败，请重试")


def _enter_node(ticket, node):
    """进入流程节点：approval 设审批人并通知，cc 记录抄送后自动前进，
    end 完成工单并通知发起人。"""
    ntype = node.get("type")
    data = node.get("data") or {}
    label = data.get("label") or node.get("id")
    if ntype == "approval":
        users = list(resolve_assignees(node))
        ticket.current_node_id = node["id"]
        ticket.current_node_name = label
        ticket.save(update_fields=["current_node_id", "current_node_name",
                                   "updated_at"])
        ticket.current_assignees.set(users)
        if users:
            _notify(ticket, users, TicketNotification.Type.TODO,
                    f"待审批：{ticket.title}",
                    f"工单 {ticket.sn}「{ticket.title}」等待你审批"
                    f"（节点：{label}）")
    elif ntype == "cc":
        TicketFlowRecord.objects.create(
            ticket=ticket, node_id=node["id"], node_name=label,
            action=TicketFlowRecord.Action.CC,
            operator=None, operator_name="系统", comment=f"抄送：{label}")
        users = list(resolve_assignees(node))
        if users:
            _notify(ticket, users, TicketNotification.Type.CC,
                    f"抄送：{ticket.title}",
                    f"工单 {ticket.sn}「{ticket.title}」抄送给你",
                    outbound=False)
        _enter_node(ticket, _next_node(ticket.flow_snapshot, node["id"]))
    elif ntype == "end":
        ticket.status = Ticket.Status.COMPLETED
        ticket.finished_at = timezone.now()
        ticket.current_node_id = None
        ticket.current_node_name = None
        ticket.save(update_fields=["status", "finished_at", "current_node_id",
                                   "current_node_name", "updated_at"])
        ticket.current_assignees.clear()
        TicketFlowRecord.objects.create(
            ticket=ticket, node_id=node["id"], node_name=label,
            action=TicketFlowRecord.Action.APPROVE,
            operator=None, operator_name="系统", comment="流程已完成")
        if ticket.creator_id:
            _notify(ticket, [ticket.creator], TicketNotification.Type.RESULT,
                    f"工单已完成：{ticket.title}",
                    f"你提交的工单 {ticket.sn}「{ticket.title}」已完成")
    else:
        raise TicketError(f"非法节点类型: {ntype}")


def _write_record(ticket, action, operator, comment=""):
    TicketFlowRecord.objects.create(
        ticket=ticket,
        node_id=ticket.current_node_id,
        node_name=ticket.current_node_name,
        action=action,
        operator=operator,
        operator_name=display_name(operator),
        comment=comment,
    )


def act(ticket, user, action, comment="", target_user=None):
    """工单操作：approve/reject/transfer/cancel/urge/comment。

    权限与状态不满足时抛 TicketError（status 400/403）。
    """
    comment = comment or ""
    with transaction.atomic():
        ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)
        if ticket.status != Ticket.Status.RUNNING:
            raise TicketError("工单已结束，不能再操作")
        is_creator = ticket.creator_id == user.id
        is_assignee = ticket.current_assignees.filter(pk=user.pk).exists()
        Action = TicketFlowRecord.Action

        if action in (Action.APPROVE, Action.REJECT, Action.TRANSFER):
            if not (is_assignee or user.is_staff):
                raise TicketError("你不是当前节点的审批人", 403)
            if action == Action.APPROVE:
                _write_record(ticket, Action.APPROVE, user, comment)
                _enter_node(ticket, _next_node(ticket.flow_snapshot,
                                               ticket.current_node_id))
            elif action == Action.REJECT:
                _write_record(ticket, Action.REJECT, user, comment)
                ticket.status = Ticket.Status.REJECTED
                ticket.finished_at = timezone.now()
                ticket.current_node_id = None
                ticket.current_node_name = None
                ticket.save(update_fields=["status", "finished_at",
                                           "current_node_id",
                                           "current_node_name", "updated_at"])
                ticket.current_assignees.clear()
                if ticket.creator_id:
                    detail = f"你提交的工单 {ticket.sn}「{ticket.title}」被拒绝"
                    if comment:
                        detail += f"，意见：{comment}"
                    _notify(ticket, [ticket.creator],
                            TicketNotification.Type.RESULT,
                            f"工单被拒绝：{ticket.title}", detail)
            else:
                if target_user is None or not target_user.is_active:
                    raise TicketError("转交对象不存在或已停用")
                ticket.current_assignees.set([target_user])
                note = f"转交给 {display_name(target_user)}"
                _write_record(ticket, Action.TRANSFER, user,
                              f"{comment}（{note}）" if comment else note)
                _notify(ticket, [target_user], TicketNotification.Type.TODO,
                        f"待审批：{ticket.title}",
                        f"{display_name(user)} 将工单 {ticket.sn}"
                        f"「{ticket.title}」转交给你审批")

        elif action == Action.CANCEL:
            if not is_creator:
                raise TicketError("只有发起人可以撤销工单", 403)
            _write_record(ticket, Action.CANCEL, user, comment)
            ticket.status = Ticket.Status.CANCELED
            ticket.finished_at = timezone.now()
            ticket.current_node_id = None
            ticket.current_node_name = None
            ticket.save(update_fields=["status", "finished_at",
                                       "current_node_id", "current_node_name",
                                       "updated_at"])
            ticket.current_assignees.clear()

        elif action == Action.URGE:
            if not is_creator:
                raise TicketError("只有发起人可以催办", 403)
            now = timezone.now()
            if ticket.last_urge_at \
                    and now - ticket.last_urge_at < timedelta(hours=1):
                raise TicketError("催办过于频繁，请 1 小时后再试")
            assignees = list(ticket.current_assignees.all())
            if not assignees:
                raise TicketError("当前没有可催办的审批人")
            _notify(ticket, assignees, TicketNotification.Type.URGE,
                    f"催办：{ticket.title}",
                    f"发起人催办工单 {ticket.sn}「{ticket.title}」，请尽快处理")
            ticket.last_urge_at = now
            ticket.save(update_fields=["last_urge_at", "updated_at"])
            _write_record(ticket, Action.URGE, user, comment)

        elif action == Action.COMMENT:
            if not (is_creator or is_assignee or user.is_staff):
                raise TicketError("无权评论该工单", 403)
            if not comment.strip():
                raise TicketError("评论内容不能为空")
            _write_record(ticket, Action.COMMENT, user, comment)

        else:
            raise TicketError(f"不支持的操作: {action}")
    return ticket


def _notify(ticket, users, ntype, title, content, outbound=True):
    """批量站内信 + 可选外发通知（走流程配置的渠道，异常不阻断主流程）。"""
    users = list({u.pk: u for u in users if u}.values())
    if users:
        TicketNotification.objects.bulk_create([
            TicketNotification(user=u, ticket=ticket, type=ntype,
                               title=title, content=content)
            for u in users
        ])
    if not outbound or ticket.process is None:
        return
    channels = ticket.process.notify_channels.filter(enabled=True)
    if not channels.exists():
        return
    from apps.notify.senders import notify_send

    try:
        notify_send(channels, title, content, source=f"ticket.{ntype}")
    except Exception:  # noqa: BLE001 外发失败不阻断主流程
        logger.exception("工单 %s 外发通知失败", ticket.sn)

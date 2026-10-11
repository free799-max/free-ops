"""移除模板片段（AppTemplateSnippet）功能。

渲染机制只保留参数（${VAR}/{{ VAR }}）与附加容器（container()），
{% include "name" %} / {{ include("name") | indent(N, true) }} 不再支持。
本迁移先把存量数据（AppTemplate 的 server_config/kube_config、
AppContainerTemplate.template）中的 include 按片段内容内联展开
（嵌套 include 递归展开，深度上限 10 防循环），再删除片段表。
"""

import re

from django.db import migrations

# 语句式独占一行：{% include "name" %}（可带前导缩进）
_STMT_RE = re.compile(
    r'(?P<indent>[ \t]*)\{%[-+]?\s*include\s+["\']'
    r'(?P<name>[\w-]+)["\']\s*[-+]?%\}[ \t]*$')
# 表达式式：{{ include("name") }} 或 {{ include("name") | indent(N, true) }}
_EXPR_RE = re.compile(
    r'\{\{[-+]?\s*include\(["\'](?P<name>[\w-]+)["\']\)\s*'
    r'(?:\|\s*indent\((?P<width>\d+)\s*(?:,\s*true\s*)?\))?\s*[-+]?\}\}')


def _indent_block(text, width):
    pad = " " * width
    return "\n".join(
        (pad + line) if line.strip() else line
        for line in text.split("\n"))


def _inline(text, bodies, depth=0):
    """把文本中的 include 引用替换为片段内容（递归展开）。"""
    if not isinstance(text, str) or "include" not in text or depth > 10:
        return text

    def expand(name):
        return _inline(bodies[name], bodies, depth + 1).rstrip("\n")

    def expr_sub(m):
        if m.group("name") not in bodies:
            return m.group(0)
        width = int(m.group("width") or 0)
        return _indent_block(expand(m.group("name")), width)

    out_lines = []
    for line in text.split("\n"):
        sm = _STMT_RE.fullmatch(line)
        if sm and sm.group("name") in bodies:
            width = len(sm.group("indent").expandtabs(4))
            if width == 0 and out_lines:
                # lstrip_blocks 下 col 0 的语句 include 会把内容顶到行首；
                # 上一行有缩进时按其子级对齐（如 metadata: 下的 labels）
                prev = out_lines[-1]
                prev_indent = len(prev) - len(prev.lstrip())
                if prev.strip() and prev_indent > 0:
                    width = prev_indent
            out_lines.append(_indent_block(expand(sm.group("name")), width))
            continue
        out_lines.append(_EXPR_RE.sub(expr_sub, line))
    return "\n".join(out_lines)


def _walk(value, bodies):
    if isinstance(value, str):
        return _inline(value, bodies)
    if isinstance(value, list):
        return [_walk(v, bodies) for v in value]
    if isinstance(value, dict):
        return {k: _walk(v, bodies) for k, v in value.items()}
    return value


def inline_snippets(apps, schema_editor):
    AppTemplateSnippet = apps.get_model("cicd", "AppTemplateSnippet")
    bodies = {
        s.name: s.body for s in AppTemplateSnippet.objects.all() if s.name
    }
    if not bodies:
        return
    AppTemplate = apps.get_model("cicd", "AppTemplate")
    for tpl in AppTemplate.objects.all():
        new_server = _walk(tpl.server_config, bodies)
        new_kube = _walk(tpl.kube_config, bodies)
        if new_server != tpl.server_config or new_kube != tpl.kube_config:
            tpl.server_config = new_server
            tpl.kube_config = new_kube
            tpl.save(update_fields=["server_config", "kube_config"])
    AppContainerTemplate = apps.get_model("cicd", "AppContainerTemplate")
    for ct in AppContainerTemplate.objects.all():
        new_template = _inline(ct.template, bodies)
        if new_template != ct.template:
            ct.template = new_template
            ct.save(update_fields=["template"])


class Migration(migrations.Migration):

    dependencies = [
        ("cicd", "0027_container_templates"),
    ]

    operations = [
        migrations.RunPython(inline_snippets, migrations.RunPython.noop),
        migrations.DeleteModel(name="AppTemplateSnippet"),
    ]

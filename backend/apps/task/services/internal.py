"""内部任务只允许调用显式注册的操作。请求参数不会用于导入代码。"""

from apps.cmdb.sync.tasks import AssetSync

from .variables import VariableError


ACTIONS = {(AssetSync.module, AssetSync.action): AssetSync}


def resolve(inputs):
    if isinstance(inputs, dict):
        module, action = inputs.get("module"), inputs.get("action")
        if isinstance(module, str) and isinstance(action, str):
            handler = ACTIONS.get((module, action))
            if handler:
                return handler
    raise VariableError("请选择已注册的内部模块和操作")


def catalog():
    return [
        {"module": module, "action": action, "label": handler.label, "fields": handler.fields}
        for (module, action), handler in ACTIONS.items()
    ]

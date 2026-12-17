"""业务流程回调注册表：流程引擎与工单等业务模块解耦。"""

from __future__ import annotations

import importlib

_HANDLERS: dict[str, object] = {}


def register_business_handler(business_type: str, handler: object) -> None:
    _HANDLERS[business_type] = handler


def get_business_handler(business_type: str):
    if not business_type:
        return None
    if business_type not in _HANDLERS and business_type == "ticket":
        try:
            importlib.import_module("apps.ticket.handlers")
        except Exception:  # noqa: BLE001 未安装或迁移期允许无处理器
            pass
    return _HANDLERS.get(business_type)


def dispatch_business(instance, method: str, *args, **kwargs) -> None:
    handler = get_business_handler(instance.business_type)
    if handler is None:
        return
    func = getattr(handler, method, None)
    if callable(func):
        func(instance, *args, **kwargs)

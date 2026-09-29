from rest_framework.views import exception_handler
from rest_framework.response import Response


def api_exception_handler(exc, context):
    """统一错误响应格式：{code, message, data}，与前端拦截器约定一致。"""
    response = exception_handler(exc, context)
    if response is None:
        return response

    detail = response.data
    if isinstance(detail, dict) and "detail" in detail:
        message = str(detail["detail"])
    elif isinstance(detail, dict):
        # 校验错误：取第一条
        parts = []
        for field, errors in detail.items():
            if isinstance(errors, (list, tuple)):
                parts.append(f"{field}: {errors[0]}")
            else:
                parts.append(f"{field}: {errors}")
        message = "; ".join(parts)
    elif isinstance(detail, list):
        message = str(detail[0]) if detail else "error"
    else:
        message = str(detail)

    response.data = {"code": response.status_code, "message": message, "data": detail}
    return response

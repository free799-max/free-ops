from rest_framework.renderers import JSONRenderer


class ApiResponseRenderer(JSONRenderer):
    """把 2xx 响应统一包装为 {code: 0, message, data}。

    已是该格式（分页类/错误处理器的输出，即含 "code" 键）则原样返回。
    """

    def render(self, data, accepted_media_type=None, renderer_context=None):
        response = (renderer_context or {}).get("response")
        # 204 不允许带响应体（带 Content-Length 会让 node 代理解析报错），原样留空
        if response is not None and response.status_code == 204:
            return b""
        if (
            response is not None
            and response.status_code < 400
            and not (
                isinstance(data, dict)
                and "code" in data
                and "message" in data
            )
        ):
            data = {"code": 0, "message": "success", "data": data}
        return super().render(data, accepted_media_type, renderer_context)

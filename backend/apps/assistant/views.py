import json

import httpx
from asgiref.sync import async_to_sync, sync_to_async
from django.db.models import Count
from django.http import JsonResponse, StreamingHttpResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.users.authentication import ApiKeyAuthentication

from .serializers import (
    AiModelConfigSerializer, AssistantMessageSerializer,
    AssistantSessionSerializer, ChatInputSerializer, ConfirmInputSerializer,
)
from .models import AiModelConfig, AssistantMessage, AssistantSession
from .agent import run_chat
from .llm import get_default_config_sync, test_connection
from .providers import provider_catalog
from .services import confirm_action


def ok(data, message="success", status_code=200):
    return Response({"code": 0, "message": message, "data": data},
                    status=status_code)


class AiModelConfigViewSet(viewsets.ModelViewSet):
    """AI 模型配置，仅管理员可读写。"""

    queryset = AiModelConfig.objects.order_by("-is_default", "id")
    serializer_class = AiModelConfigSerializer
    permission_classes = [IsAuthenticated, IsAdminUser]
    pagination_class = None

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=False, methods=["get"])
    def providers(self, request):
        """供应商目录，前端下拉与地址预填共用同一份数据。"""
        return ok(provider_catalog())

    @action(detail=False, methods=["post"])
    def discover(self, request):
        """实时取供应商的 /models 列表，避免预置模型名过期。"""
        provider = (request.data.get("provider") or "compatible").strip()
        base_url = (request.data.get("base_url") or "").strip().rstrip("/")
        api_key = (request.data.get("api_key") or "").strip()
        config_id = request.data.get("config_id")
        if config_id:
            config = AiModelConfig.objects.filter(pk=config_id).first()
            if config:
                base_url = base_url or config.base_url.rstrip("/")
                api_key = api_key or config.resolved_api_key()

        if provider == "azure_openai":
            return Response(
                {"code": 400, "data": None,
                 "message": "Azure OpenAI 使用部署名，请直接填写模型名"},
                status=400,
            )
        if not base_url.startswith(("http://", "https://")):
            return Response(
                {"code": 400, "data": None, "message": "请先填写正确的接口地址"},
                status=400,
            )

        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        try:
            with httpx.Client(timeout=12) as client:
                resp = client.get(f"{base_url}/models", headers=headers)
        except Exception:
            return Response(
                {"code": 502, "data": None,
                 "message": "无法连接模型服务，请检查接口地址与网络"},
                status=502,
            )

        if resp.status_code in (401, 403):
            return Response(
                {"code": 502, "data": None,
                 "message": "鉴权失败，请检查 API Key"},
                status=502,
            )
        if resp.status_code == 404:
            return Response(
                {"code": 502, "data": None,
                 "message": "该地址没有 /models 接口，请手工填写模型名"},
                status=502,
            )
        if resp.status_code >= 400:
            return Response(
                {"code": 502, "data": None,
                 "message": f"模型服务返回 {resp.status_code}，请手工填写模型名"},
                status=502,
            )

        try:
            payload = resp.json()
        except ValueError:
            return Response(
                {"code": 502, "data": None,
                 "message": "返回内容不是 JSON，请手工填写模型名"},
                status=502,
            )
        items = payload.get("data") if isinstance(payload, dict) else payload
        if not isinstance(items, list):
            items = []
        models = sorted({
            str(item.get("id")).strip()
            for item in items
            if isinstance(item, dict) and item.get("id")
        })
        return ok({"models": models[:500], "count": len(models)})

    @action(detail=True, methods=["post"])
    def test(self, request, pk=None):
        config = self.get_object()
        result = async_to_sync(test_connection)(config)
        config.last_test_ok = result.get("ok")
        config.last_test_latency_ms = result.get("latency_ms")
        config.last_test_at = timezone.now()
        config.last_test_error = (result.get("error") or "")[:255]
        config.save(update_fields=[
            "last_test_ok", "last_test_latency_ms", "last_test_at",
            "last_test_error",
        ])
        if not result.get("ok"):
            return Response(
                {"code": 502, "message": result.get("error") or "连接失败",
                 "data": result},
                status=502,
            )
        return ok(result)


class AssistantSessionViewSet(viewsets.ModelViewSet):
    serializer_class = AssistantSessionSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = None
    http_method_names = ["get", "post", "delete", "head", "options"]

    def get_queryset(self):
        return (
            AssistantSession.objects
            .filter(user=self.request.user, archived=False)
            .annotate(message_count=Count("messages"))
            .order_by("-updated_at")
        )

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    def destroy(self, request, *args, **kwargs):
        session = self.get_object()
        session.archived = True
        session.save(update_fields=["archived"])
        return Response(status=204)

    @action(detail=True, methods=["get"])
    def messages(self, request, pk=None):
        session = self.get_object()
        rows = (
            AssistantMessage.objects
            .filter(session=session)
            .order_by("created_at")[:200]
        )
        return ok(AssistantMessageSerializer(rows, many=True).data)


class AssistantHealthView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            config = get_default_config_sync()
            payload = {
                "ok": True,
                "model": config.model,
                "model_name": config.name,
                "provider": config.provider,
            }
        except Exception as exc:
            payload = {"ok": False, "message": str(exc)}
        return ok(payload)


def _authenticate(request):
    """在普通 Django 视图里复用 JWT / API Key 认证。"""
    from rest_framework.request import Request
    from rest_framework_simplejwt.authentication import JWTAuthentication

    drf_request = Request(request)
    for authentication in (JWTAuthentication(), ApiKeyAuthentication()):
        try:
            result = authentication.authenticate(drf_request)
        except Exception:
            continue
        if result:
            return result[0]
    return None


async def _get_session(user, session_id):
    return await AssistantSession.objects.filter(
        pk=session_id, user=user, archived=False
    ).afirst()


def _sse(event: dict) -> str:
    return (
        f"event: {event.get('type', 'message')}\n"
        f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"
    )


def _sse_response(generator) -> StreamingHttpResponse:
    response = StreamingHttpResponse(generator, content_type="text/event-stream")
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"
    return response


@csrf_exempt
async def chat_view(request, session_id):
    if request.method != "POST":
        return JsonResponse({"code": 405, "message": "Method Not Allowed"}, status=405)
    user = await sync_to_async(_authenticate, thread_sensitive=True)(request)
    if user is None:
        return JsonResponse(
            {"code": 401, "message": "登录已过期，请重新登录", "data": None},
            status=401,
        )
    session = await _get_session(user, session_id)
    if session is None:
        return JsonResponse(
            {"code": 404, "message": "会话不存在", "data": None}, status=404
        )
    body = await sync_to_async(lambda: request.body, thread_sensitive=True)()
    try:
        payload = json.loads(body or b"{}")
    except ValueError:
        return JsonResponse(
            {"code": 400, "message": "请求体不是合法 JSON", "data": None},
            status=400,
        )
    serializer = ChatInputSerializer(data=payload)
    if not serializer.is_valid():
        return JsonResponse(
            {"code": 400, "message": "消息不能为空", "data": None}, status=400
        )

    auth_header = await sync_to_async(
        lambda: request.META.get("HTTP_AUTHORIZATION", ""),
        thread_sensitive=True,
    )()
    text = serializer.validated_data["message"]

    async def stream():
        async for event in run_chat(user, session, text, auth_header):
            yield _sse(event)

    return _sse_response(stream())


@csrf_exempt
async def confirm_view(request, action_id):
    if request.method != "POST":
        return JsonResponse({"code": 405, "message": "Method Not Allowed"}, status=405)
    user = await sync_to_async(_authenticate, thread_sensitive=True)(request)
    if user is None:
        return JsonResponse(
            {"code": 401, "message": "登录已过期，请重新登录", "data": None},
            status=401,
        )
    body = await sync_to_async(lambda: request.body, thread_sensitive=True)()
    try:
        payload = json.loads(body or b"{}")
    except ValueError:
        payload = {}
    serializer = ConfirmInputSerializer(data=payload)
    decision = "cancel"
    if serializer.is_valid():
        decision = serializer.validated_data["decision"]
    auth_header = await sync_to_async(
        lambda: request.META.get("HTTP_AUTHORIZATION", ""),
        thread_sensitive=True,
    )()

    async def stream():
        async for event in confirm_action(
            str(action_id), user, decision, auth_header
        ):
            yield _sse(event)

    return _sse_response(stream())


@csrf_exempt
async def sse_probe(request):
    """连通性自检，方便排查代理是否缓冲 SSE。"""

    async def stream():
        yield _sse({"type": "done", "message_id": "", "usage": {}})

    return _sse_response(stream())

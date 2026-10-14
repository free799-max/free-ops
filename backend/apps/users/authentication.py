"""API Key 认证：支持 Authorization: Api-Key <key> 或 X-API-Key: <key>。"""

import hashlib
from datetime import timedelta

from django.utils import timezone
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from .models import ApiKey

# 距上次使用时间超过该间隔才更新 last_used_at，避免每次请求都写库
LAST_USED_UPDATE_INTERVAL = timedelta(seconds=60)


class ApiKeyAuthentication(BaseAuthentication):
    def authenticate(self, request):
        raw_key = self._get_raw_key(request)
        if not raw_key:
            return None

        key_hash = hashlib.sha256(raw_key.encode()).hexdigest()
        api_key = ApiKey.objects.select_related("user").filter(key_hash=key_hash).first()
        if api_key is None:
            # 找不到交给其他认证类处理
            return None
        if not api_key.is_active:
            raise AuthenticationFailed("API Key 已禁用")
        if api_key.expires_at is not None and api_key.expires_at <= timezone.now():
            raise AuthenticationFailed("API Key 已过期")
        if not api_key.user.is_active:
            raise AuthenticationFailed("API Key 关联用户已禁用")

        now = timezone.now()
        if api_key.last_used_at is None or now - api_key.last_used_at > LAST_USED_UPDATE_INTERVAL:
            api_key.last_used_at = now
            api_key.save(update_fields=["last_used_at"])
        return api_key.user, api_key

    def _get_raw_key(self, request):
        header = request.META.get("HTTP_AUTHORIZATION", "")
        if header.startswith("Api-Key "):
            return header[len("Api-Key "):].strip()
        return request.META.get("HTTP_X_API_KEY", "").strip() or None

    def authenticate_header(self, request):
        return "Api-Key"

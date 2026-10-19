"""主密钥自检：加密 → 解密回环，验证 SECRET_ENCRYPTION_KEY 可用。"""

from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import BaseCommand, CommandError

from apps.secret.crypto import decrypt_str, encrypt_str


class Command(BaseCommand):
    help = "校验 SECRET_ENCRYPTION_KEY 主密钥可用（加解密回环）"

    def handle(self, *args, **options):
        probe = "secret-check-probe"
        try:
            plain = decrypt_str(encrypt_str(probe))
        except ImproperlyConfigured as e:
            raise CommandError(str(e)) from e
        if plain != probe:
            raise CommandError("回环校验失败：解密结果不一致")
        self.stdout.write(self.style.SUCCESS(
            "SECRET_ENCRYPTION_KEY 可用（加解密回环通过）"))

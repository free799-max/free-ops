"""密钥加解密：Fernet 对称加密，主密钥走环境变量 SECRET_ENCRYPTION_KEY。

主密钥生成：
    python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
未配置主密钥时平台其他功能不受影响，仅在加解密调用时抛
ImproperlyConfigured（部署自检可用 manage.py secret_check）。
"""

import os

from django.core.exceptions import ImproperlyConfigured


def get_fernet():
    """按环境变量构造 Fernet；未配置或格式非法时抛 ImproperlyConfigured。"""
    from cryptography.fernet import Fernet

    key = os.environ.get("SECRET_ENCRYPTION_KEY", "").strip()
    if not key:
        raise ImproperlyConfigured(
            "未配置 SECRET_ENCRYPTION_KEY 环境变量，无法使用密钥库；"
            "请用 Fernet.generate_key() 生成主密钥并注入运行环境")
    try:
        return Fernet(key.encode())
    except (ValueError, TypeError) as e:
        raise ImproperlyConfigured(
            f"SECRET_ENCRYPTION_KEY 格式非法（须为 Fernet.generate_key() "
            f"生成的 32 字节 urlsafe base64）：{e}")


def encrypt_str(plain: str) -> str:
    """明文 → Fernet 密文（str）。"""
    return get_fernet().encrypt(plain.encode("utf-8")).decode("ascii")


def decrypt_str(token: str) -> str:
    """Fernet 密文 → 明文；密文损坏/主密钥不符时抛 ValueError。"""
    from cryptography.fernet import InvalidToken

    try:
        return get_fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken:
        raise ValueError("密钥解密失败：密文损坏或主密钥不匹配") from None

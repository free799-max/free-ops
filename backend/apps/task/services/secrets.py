"""密钥解析与日志脱敏。"""

from apps.secret.services import resolve_value

SECRET_PREFIX = "secret://"
MASK = "***"


class SecretResolveError(ValueError):
    pass


def resolve_ref(raw, *, source: str):
    if not isinstance(raw, str) or not raw.startswith(SECRET_PREFIX):
        return raw
    try:
        return resolve_value(raw, source=source)
    except Exception as exc:
        raise SecretResolveError(f"密钥解析失败 {raw}: {exc}") from exc


def resolve_context(context: dict, *, source: str):
    """递归解析 secret:// 引用，返回 (resolved_context, secret_values)。

    secret_values 用于日志脱敏；解析后的明文只存在于内存和工作目录的
    0600 临时文件中，不写数据库。
    """
    found = []

    def walk(value):
        if isinstance(value, str) and value.startswith(SECRET_PREFIX):
            plain = resolve_ref(value, source=source)
            if plain:
                found.append(str(plain))
            return plain
        if isinstance(value, dict):
            return {key: walk(item) for key, item in value.items()}
        if isinstance(value, list):
            return [walk(item) for item in value]
        return value

    resolved = walk(context)
    return resolved, sorted(set(found), key=len, reverse=True)


def redact(text: str, secret_values) -> str:
    if not text:
        return text
    masked = text
    for secret in secret_values or ():
        if secret and len(secret) >= 4:
            masked = masked.replace(secret, MASK)
    return masked

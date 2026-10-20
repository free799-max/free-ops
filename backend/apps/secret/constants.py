"""密钥类型、字段规范与用途映射的单一事实来源。

密钥值统一加密存放在 Secret.value 中：
- 单字段类型（密码、令牌、私钥等）仍以明文密文写入，兼容历史数据；
- 多字段类型（例如 TLS 证书 + 私钥）使用带版本标记的 JSON 信封，
  避免与「内容本身就是 JSON」的自定义密钥混淆。

非敏感信息（用户名、端口、AccessKey ID 等）单独存放，列表和选择器
无需解密即可展示，解决「下拉里只有名字、不知道选的是什么」的问题。
"""

# 密钥类型：前端「新建密钥」的类型画廊与后端 choices 保持一致
SECRET_TYPE_CHOICES = [
    ("password", "通用密码"),
    ("account_password", "主机账号"),
    ("ssh_key", "SSH 私钥"),
    ("api_token", "API 令牌"),
    ("access_key", "云访问密钥"),
    ("kubeconfig", "Kubeconfig"),
    ("tls_cert", "TLS 证书"),
    ("custom", "自定义"),
]

SECRET_TYPE_LABELS = dict(SECRET_TYPE_CHOICES)

SECRET_FIELD_LABELS = {
    "password": "密码",
    "private_key": "私钥",
    "passphrase": "私钥口令",
    "token": "令牌",
    "secret_access_key": "SecretAccessKey",
    "kubeconfig": "Kubeconfig",
    "cert": "证书链",
    "ca": "CA 证书",
    "content": "内容",
}

METADATA_FIELD_LABELS = {
    "port": "端口",
    "access_key_id": "AccessKey ID",
    "cluster": "集群",
    "become": "提权方式",
    "become_user": "提权用户",
    "format": "格式",
}

# 多字段密文的信封标记；只认这个结构，普通 JSON 自定义密钥不受影响
SECRET_ENVELOPE_KEY = "__freeops_secret_v1__"

# 每种类型的加密字段、必填字段、可展示元数据与用户名策略。
# username: required / optional / none
SECRET_TYPE_SPECS = {
    "password": {
        "primary": "password",
        "secret_fields": ("password",),
        "required": ("password",),
        "metadata_fields": (),
        "username": "optional",
    },
    "account_password": {
        "primary": "password",
        "secret_fields": ("password",),
        "required": ("password",),
        "metadata_fields": ("port", "become", "become_user"),
        "username": "required",
    },
    "ssh_key": {
        "primary": "private_key",
        "secret_fields": ("private_key", "passphrase"),
        "required": ("private_key",),
        "metadata_fields": ("port",),
        "username": "optional",
    },
    "api_token": {
        "primary": "token",
        "secret_fields": ("token",),
        "required": ("token",),
        "metadata_fields": (),
        "username": "optional",
    },
    "access_key": {
        "primary": "secret_access_key",
        "secret_fields": ("secret_access_key",),
        "required": ("secret_access_key",),
        "metadata_fields": ("access_key_id",),
        "required_metadata": ("access_key_id",),
        "username": "none",
    },
    "kubeconfig": {
        "primary": "kubeconfig",
        "secret_fields": ("kubeconfig",),
        "required": ("kubeconfig",),
        "metadata_fields": ("cluster",),
        "username": "none",
    },
    "tls_cert": {
        "primary": "cert",
        "secret_fields": ("cert", "private_key", "ca"),
        "required": ("cert", "private_key"),
        "metadata_fields": (),
        "username": "none",
    },
    "custom": {
        "primary": "content",
        "secret_fields": ("content",),
        "required": ("content",),
        "metadata_fields": ("format",),
        "username": "none",
    },
}

# 凭证用途：与 CMDB 字段解耦，实例级绑定优先于模型默认
USAGE_CHOICES = [
    ("password", "登录密码"),
    ("ssh_key", "SSH 私钥"),
    ("api_token", "API 令牌"),
    ("kubeconfig", "Kubeconfig"),
]

USAGE_LABELS = dict(USAGE_CHOICES)

# 用途允许的密钥类型：绑定接口强校验，避免把密码绑到 SSH 私钥槽位
USAGE_SECRET_TYPES = {
    "password": ("password", "account_password"),
    "ssh_key": ("ssh_key",),
    "api_token": ("api_token",),
    "kubeconfig": ("kubeconfig",),
}

# 元数据长度/范围约束（仅非敏感信息）
METADATA_TEXT_MAX = 255

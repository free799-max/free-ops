import {
  SECRET_TYPE_LABELS,
  type Secret,
  type SecretMetadata,
  type SecretOption,
  type SecretType,
  type SecretUsage
} from "@/api/secret";

/** 新建/编辑密钥时的动态字段 */
export interface SecretFieldDef {
  key: string;
  label: string;
  placeholder: string;
  type: "text" | "password" | "textarea" | "number" | "select";
  required?: boolean;
  rows?: number;
  options?: Array<{ label: string; value: string }>;
  help?: string;
  mono?: boolean;
}

/** 密钥类型的展示与表单定义（前后端类型规范保持一致） */
export interface SecretTypeMeta {
  type: SecretType;
  label: string;
  summary: string;
  examples: string;
  icon: string;
  color: string;
  group: "account" | "key" | "token" | "other";
  usage: SecretUsage[];
  username: "required" | "optional" | "none";
  fields: SecretFieldDef[];
  metadataFields: SecretFieldDef[];
  /** 元数据字段是否需要排在敏感字段之前（如 AccessKey ID） */
  metaFirst?: boolean;
}

const PORT_FIELD: SecretFieldDef = {
  key: "port",
  label: "端口",
  placeholder: "22",
  type: "number",
  help: "默认取 CMDB ssh_port，缺省 22"
};

export const SECRET_TYPE_META: Record<SecretType, SecretTypeMeta> = {
  account_password: {
    type: "account_password",
    label: "主机账号",
    summary: "服务器登录账号 + 密码",
    examples: "root / ops / deploy 等 SSH 账号",
    icon: "ri:shield-user-line",
    color: "#7c3aed",
    group: "account",
    usage: ["password"],
    username: "required",
    fields: [
      {
        key: "password",
        label: "登录密码",
        placeholder: "输入该账号的登录密码",
        type: "password",
        required: true
      }
    ],
    metadataFields: [
      PORT_FIELD,
      {
        key: "become",
        label: "提权方式",
        placeholder: "不需要",
        type: "select",
        options: [
          { label: "不需要提权", value: "" },
          { label: "sudo（需输入密码）", value: "sudo" },
          { label: "sudo（免密）", value: "sudo_nopasswd" }
        ]
      },
      {
        key: "become_user",
        label: "提权用户",
        placeholder: "root",
        type: "text"
      }
    ]
  },
  ssh_key: {
    type: "ssh_key",
    label: "SSH 私钥",
    summary: "服务器私钥登录，可附带账号与口令",
    examples: "id_rsa / id_ed25519 私钥",
    icon: "ri:key-2-line",
    color: "#d97706",
    group: "key",
    usage: ["ssh_key"],
    username: "optional",
    fields: [
      {
        key: "private_key",
        label: "私钥内容",
        placeholder: "-----BEGIN OPENSSH PRIVATE KEY-----",
        type: "textarea",
        required: true,
        rows: 6,
        mono: true
      },
      {
        key: "passphrase",
        label: "私钥口令",
        placeholder: "私钥未加密时留空",
        type: "password",
        help: "用于解锁私钥"
      }
    ],
    metadataFields: [PORT_FIELD]
  },
  password: {
    type: "password",
    label: "通用密码",
    summary: "数据库 / 中间件 / 应用账号密码",
    examples: "MySQL root、Redis requirepass、应用 admin",
    icon: "ri:lock-password-line",
    color: "#2563eb",
    group: "account",
    usage: ["password"],
    username: "optional",
    fields: [
      {
        key: "password",
        label: "密码",
        placeholder: "输入密码",
        type: "password",
        required: true
      }
    ],
    metadataFields: []
  },
  api_token: {
    type: "api_token",
    label: "API 令牌",
    summary: "平台 / 集群 / 第三方服务的访问令牌",
    examples: "GitLab Token、K8s Bearer Token、Webhook Secret",
    icon: "ri:shield-keyhole-line",
    color: "#0891b2",
    group: "token",
    usage: ["api_token"],
    username: "optional",
    fields: [
      {
        key: "token",
        label: "令牌",
        placeholder: "粘贴 Token / Secret",
        type: "password",
        required: true
      }
    ],
    metadataFields: []
  },
  access_key: {
    type: "access_key",
    label: "云访问密钥",
    summary: "阿里云 / AWS 等 AccessKey 对",
    examples: "LTAI... / AKIA... + SecretAccessKey",
    icon: "ri:cloud-line",
    color: "#059669",
    group: "token",
    usage: ["password", "api_token"],
    username: "none",
    fields: [
      {
        key: "secret_access_key",
        label: "Secret Key",
        placeholder: "输入 SecretAccessKey",
        type: "password",
        required: true
      }
    ],
    metadataFields: [
      {
        key: "access_key_id",
        label: "AccessKey ID",
        placeholder: "LTAI... / AKIA...",
        type: "text",
        required: true
      }
    ],
    metaFirst: true
  },
  kubeconfig: {
    type: "kubeconfig",
    label: "Kubeconfig",
    summary: "Kubernetes 集群访问配置",
    examples: "kubectl config view --raw 的输出",
    icon: "ri:server-line",
    color: "#326ce5",
    group: "key",
    usage: ["kubeconfig"],
    username: "none",
    fields: [
      {
        key: "kubeconfig",
        label: "Kubeconfig",
        placeholder: "apiVersion: v1\nclusters: ...",
        type: "textarea",
        required: true,
        rows: 7,
        mono: true
      }
    ],
    metadataFields: [
      {
        key: "cluster",
        label: "集群标识",
        placeholder: "如 prod-hz",
        type: "text"
      }
    ]
  },
  tls_cert: {
    type: "tls_cert",
    label: "TLS 证书",
    summary: "证书链 + 私钥，可附带 CA",
    examples: "HTTPS 证书、gRPC 双向认证证书",
    icon: "ri:shield-check-line",
    color: "#16a34a",
    group: "key",
    usage: ["password"],
    username: "none",
    fields: [
      {
        key: "cert",
        label: "证书链",
        placeholder: "-----BEGIN CERTIFICATE-----",
        type: "textarea",
        required: true,
        rows: 5,
        mono: true
      },
      {
        key: "private_key",
        label: "私钥",
        placeholder: "-----BEGIN PRIVATE KEY-----",
        type: "textarea",
        required: true,
        rows: 5,
        mono: true
      },
      {
        key: "ca",
        label: "CA 证书",
        placeholder: "选填",
        type: "textarea",
        rows: 4,
        mono: true
      }
    ],
    metadataFields: []
  },
  custom: {
    type: "custom",
    label: "自定义",
    summary: "无法归类的文本 / JSON 凭据",
    examples: "加密串、第三方 SDK 配置",
    icon: "ri:file-text-line",
    color: "#64748b",
    group: "other",
    usage: ["password", "api_token"],
    username: "none",
    fields: [
      {
        key: "content",
        label: "内容",
        placeholder: "输入需要加密保存的内容",
        type: "textarea",
        required: true,
        rows: 6,
        mono: true
      }
    ],
    metadataFields: [
      {
        key: "format",
        label: "格式",
        placeholder: "text",
        type: "select",
        options: [
          { label: "纯文本", value: "text" },
          { label: "JSON", value: "json" }
        ]
      }
    ]
  }
};

export const SECRET_TYPE_GROUPS: Array<{
  label: string;
  types: SecretType[];
}> = [
  { label: "账号与密码", types: ["account_password", "password"] },
  { label: "密钥与证书", types: ["ssh_key", "kubeconfig", "tls_cert"] },
  { label: "令牌与云凭证", types: ["api_token", "access_key"] },
  { label: "其他", types: ["custom"] }
];

export const SECRET_TYPE_OPTIONS = SECRET_TYPE_GROUPS.map(group => ({
  type: "group" as const,
  label: group.label,
  key: group.label,
  children: group.types.map(type => ({
    label: SECRET_TYPE_META[type].label,
    value: type
  }))
}));

export function secretTypeMeta(type: SecretType | null | undefined) {
  return (type && SECRET_TYPE_META[type]) || SECRET_TYPE_META.custom;
}

/** 资源类型：决定配置凭证弹窗展示哪些槽位 */
export type ResourceKind = "host" | "k8s" | "generic";

export interface CredentialSlot {
  usage: SecretUsage;
  label: string;
  description: string;
  icon: string;
  color: string;
  /** 与后端用途强校验保持一致 */
  acceptedTypes: SecretType[];
  /** 新建时默认使用的类型 */
  primaryType: SecretType;
  /** 同一组内互斥的登录方式（主机密码/密钥、K8s kubeconfig/token） */
  authGroup?: "host" | "k8s";
}

const HOST_MODEL_CODES = new Set([
  "vm",
  "physical_machine",
  "cloud_vm",
  "host",
  "server",
  "bare_metal"
]);

const K8S_MODEL_CODES = new Set(["k8s_cluster", "kubernetes", "k8s"]);

export function detectResourceKind(
  modelCode: string,
  fieldCodes: string[] = []
): ResourceKind {
  const code = (modelCode || "").toLowerCase();
  const fields = new Set(fieldCodes);
  if (
    K8S_MODEL_CODES.has(code) ||
    code.includes("k8s") ||
    code.includes("kubernetes") ||
    fields.has("api_server") ||
    fields.has("kubeconfig")
  ) {
    return "k8s";
  }
  if (
    HOST_MODEL_CODES.has(code) ||
    fields.has("ssh_user") ||
    fields.has("ssh_port") ||
    fields.has("ssh_auth_type")
  ) {
    return "host";
  }
  return "generic";
}

export function buildCredentialSlots(kind: ResourceKind): CredentialSlot[] {
  if (kind === "host") {
    return [
      {
        usage: "password",
        label: "密码登录",
        description: "使用主机账号 + 密码，凭证内可指定账号与端口",
        icon: "ri:lock-password-line",
        color: "#2563eb",
        acceptedTypes: ["account_password", "password"],
        primaryType: "account_password",
        authGroup: "host"
      },
      {
        usage: "ssh_key",
        label: "密钥登录",
        description: "使用 SSH 私钥，可附带私钥口令",
        icon: "ri:key-2-line",
        color: "#d97706",
        acceptedTypes: ["ssh_key"],
        primaryType: "ssh_key",
        authGroup: "host"
      }
    ];
  }
  if (kind === "k8s") {
    return [
      {
        usage: "kubeconfig",
        label: "Kubeconfig",
        description: "完整的集群访问配置，优先级最高（推荐）",
        icon: "ri:server-line",
        color: "#326ce5",
        acceptedTypes: ["kubeconfig"],
        primaryType: "kubeconfig",
        authGroup: "k8s"
      },
      {
        usage: "api_token",
        label: "API 令牌",
        description: "配合 CMDB 中的 api_server 使用，作为 Kubeconfig 的替代",
        icon: "ri:shield-keyhole-line",
        color: "#0891b2",
        acceptedTypes: ["api_token"],
        primaryType: "api_token",
        authGroup: "k8s"
      }
    ];
  }
  return [
    {
      usage: "password",
      label: "账号密码",
      description: "数据库、中间件或应用的管理账号",
      icon: "ri:lock-2-line",
      color: "#2563eb",
      acceptedTypes: ["password", "account_password"],
      primaryType: "password"
    },
    {
      usage: "api_token",
      label: "API 令牌",
      description: "第三方平台或服务的访问令牌",
      icon: "ri:shield-keyhole-line",
      color: "#0891b2",
      acceptedTypes: ["api_token"],
      primaryType: "api_token"
    }
  ];
}

/** 密钥列表 / 选择器里的第二行信息：账号、端口、AK、集群等 */
export function secretDetailLine(
  secret: Pick<Secret | SecretOption, "secret_type" | "username" | "metadata">
): string {
  const meta: SecretMetadata = secret.metadata || {};
  const parts: string[] = [];
  if (secret.username) parts.push(`账号 ${secret.username}`);
  if (meta.port) parts.push(`端口 ${meta.port}`);
  if (meta.access_key_id) parts.push(`AK ${meta.access_key_id}`);
  if (meta.cluster) parts.push(`集群 ${meta.cluster}`);
  if (meta.become === "sudo" || meta.become === "sudo_nopasswd") {
    parts.push(
      `sudo${meta.become === "sudo_nopasswd" ? " 免密" : ""}${
        meta.become_user ? ` → ${meta.become_user}` : ""
      }`
    );
  }
  if (!parts.length) {
    const metaInfo = secretTypeMeta(secret.secret_type);
    return metaInfo.summary;
  }
  return parts.join(" · ");
}

/** 类型标签（兼容旧数据里可能出现的未知类型） */
export function secretTypeLabel(type: SecretType): string {
  return SECRET_TYPE_LABELS[type] || type;
}

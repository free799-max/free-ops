/** 字段类型元数据：label 与用户口径一致，icon 为 iconify ri 系列，color 为类型主题色 */
export interface FieldTypeMeta {
  label: string;
  value: string;
  icon: string;
  color: string;
}

/** 枚举选项：value 为存储值，label 为展示名（默认同 value） */
export interface EnumOption {
  label: string;
  value: string;
}

export const FIELD_TYPE_META: FieldTypeMeta[] = [
  { label: "短文本", value: "char", icon: "ri:text", color: "#3b82f6" },
  { label: "长文本", value: "text", icon: "ri:align-left", color: "#8b5cf6" },
  { label: "整数", value: "int", icon: "ri:hashtag", color: "#10b981" },
  {
    label: "浮点数",
    value: "float",
    icon: "ri:percent-line",
    color: "#06b6d4"
  },
  { label: "布尔", value: "bool", icon: "ri:toggle-line", color: "#f59e0b" },
  { label: "日期", value: "date", icon: "ri:calendar-line", color: "#ef4444" },
  {
    label: "日期时间",
    value: "datetime",
    icon: "ri:calendar-event-line",
    color: "#ec4899"
  },
  { label: "JSON", value: "json", icon: "ri:braces-line", color: "#6366f1" },
  {
    label: "密码",
    value: "password",
    icon: "ri:lock-password-line",
    color: "#64748b"
  },
  { label: "链接", value: "url", icon: "ri:link", color: "#14b8a6" },
  { label: "引用", value: "ref", icon: "ri:node-tree", color: "#a855f7" },
  { label: "枚举", value: "enum", icon: "ri:list-check", color: "#84cc16" },
  // 历史类型，仅用于展示，不进新建类型选择器
  { label: "时间", value: "time", icon: "ri:time-line", color: "#f97316" },
  {
    label: "多选枚举",
    value: "enum_multi",
    icon: "ri:list-check-2",
    color: "#65a30d"
  }
];

/** 新建字段时可选的类型（不含历史 time/enum_multi） */
const HISTORICAL_TYPES = new Set(["time", "enum_multi"]);
export const SELECTABLE_FIELD_TYPES = FIELD_TYPE_META.filter(
  t => !HISTORICAL_TYPES.has(t.value)
);

export function typeLabel(t: string) {
  return FIELD_TYPE_META.find(x => x.value === t)?.label ?? t;
}

export function typeIcon(t: string) {
  return FIELD_TYPE_META.find(x => x.value === t)?.icon ?? "ri:question-line";
}

export function typeColor(t: string) {
  return FIELD_TYPE_META.find(x => x.value === t)?.color ?? "#64748b";
}

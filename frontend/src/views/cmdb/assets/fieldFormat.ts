import dayjs from "dayjs";
import type { ModelField } from "@/api/cmdb";

/** 字段值展示格式化：空值显示 "-"，按字段类型渲染；ref 传入目标实例展示名 */
export function fmtCell(f: ModelField, value: any, refLabel?: string | null) {
  // password 字段不再存值（在密钥管理维护），统一显示占位
  if (f.field_type === "password") return "——";
  if (value === null || value === undefined || value === "") return "-";
  if (f.field_type === "bool") return value ? "是" : "否";
  if (f.field_type === "enum") {
    return f.options?.find(o => o.value === value)?.label ?? value;
  }
  if (f.field_type === "enum_multi" && Array.isArray(value)) {
    return value
      .map(v => f.options?.find(o => o.value === v)?.label ?? v)
      .join("、");
  }
  if (f.field_type === "datetime")
    return dayjs(value).format("YYYY-MM-DD HH:mm");
  if (f.field_type === "date") return dayjs(value).format("YYYY-MM-DD");
  if (f.field_type === "ref") return refLabel || `#${value}`;
  if (f.field_type === "json") return JSON.stringify(value);
  return value;
}

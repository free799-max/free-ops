import type { InstanceFilterCondition, ModelField } from "@/api/cmdb";

export const OP_LABELS: Record<string, string> = {
  contains: "包含",
  not_contains: "不包含",
  eq: "等于",
  ne: "不等于",
  starts: "开头是",
  ends: "结尾是",
  gt: "大于",
  gte: "大于等于",
  lt: "小于",
  lte: "小于等于",
  empty: "为空",
  not_empty: "非空"
};

/** 单条条件的可读文本，如「状态 等于 运行中」 */
export function condLabel(
  c: InstanceFilterCondition,
  fields: ModelField[]
): string {
  const f = fields.find(x => x.code === c.field);
  const name = f?.name ?? c.field;
  const op = OP_LABELS[c.op] ?? c.op;
  if (c.op === "empty" || c.op === "not_empty") return `${name} ${op}`;
  let v: any = c.value;
  if (f && (f.field_type === "enum" || f.field_type === "enum_multi")) {
    v = f.options?.find(o => o.value === v)?.label ?? v;
  } else if (f?.field_type === "bool") {
    v = v ? "是" : "否";
  }
  return `${name} ${op} ${v}`;
}

import formCreate from "@form-create/element-ui";
import type { FormField } from "@/api/workflow";

export const OPTION_TYPES = ["select", "radio", "checkbox"];

const CUSTOM_FIELD_TYPES: Record<string, string> = {
  user: "TicketUserSelect",
  users: "TicketUserSelect",
  project: "TicketProjectSelect",
  asset: "TicketAssetSelect",
  email: "TicketEmailInput",
  link: "TicketLinkInput",
  rich_text: "TicketRichText"
};

function normalizeOptions(options: any): Array<{ label: string; value: any }> {
  if (!Array.isArray(options)) return [];
  const result: Array<{ label: string; value: any }> = [];
  options.forEach(opt => {
    if (opt && typeof opt === "object") {
      const value = opt.value !== undefined && opt.value !== null ? opt.value : opt.label;
      const label = opt.label !== undefined && opt.label !== null && opt.label !== "" ? String(opt.label) : String(value ?? "");
      if (value === undefined || value === null || value === "" || label === "") return;
      result.push({ label, value });
    } else if (opt !== undefined && opt !== null && opt !== "") {
      result.push({ label: String(opt), value: opt });
    }
  });
  return result;
}

export function fieldToRule(field: FormField): any {
  const props: Record<string, any> = {};
  if (field.placeholder) props.placeholder = field.placeholder;
  let type = "input";

  switch (field.type) {
    case "textarea":
      type = "input";
      props.type = "textarea";
      props.autosize = { minRows: 3, maxRows: 8 };
      break;
    case "rich_text":
      type = CUSTOM_FIELD_TYPES.rich_text;
      break;
    case "number":
      type = "inputNumber";
      break;
    case "select":
      type = "select";
      props.clearable = true;
      break;
    case "radio":
      type = "radio";
      break;
    case "checkbox":
      type = "checkbox";
      break;
    case "date":
      type = "datePicker";
      props.type = "date";
      props.valueFormat = "YYYY-MM-DD";
      break;
    case "datetime":
      type = "datePicker";
      props.type = "datetime";
      props.valueFormat = "YYYY-MM-DD HH:mm:ss";
      break;
    case "switch":
      type = "switch";
      break;
    case "user":
    case "users":
      type = CUSTOM_FIELD_TYPES[field.type];
      props.multiple = field.type === "users";
      break;
    case "project":
      type = CUSTOM_FIELD_TYPES.project;
      break;
    case "asset":
      type = CUSTOM_FIELD_TYPES.asset;
      props.model_code = field.props?.model_code || "project";
      break;
    case "email":
      type = CUSTOM_FIELD_TYPES.email;
      break;
    case "link":
      type = CUSTOM_FIELD_TYPES.link;
      break;
    default:
      type = "input";
  }

  const rule: any = {
    type,
    field: field.key,
    title: field.label || field.key,
    info: "",
    $required: !!field.required,
    props
  };
  if (OPTION_TYPES.includes(field.type)) {
    rule.options = normalizeOptions(field.options);
  }
  return rule;
}

export function fieldsToRules(fields: FormField[]): any[] {
  return (fields || []).map(fieldToRule);
}

function detectFieldType(rule: any): string {
  const rawType = String(rule.type || "");
  const type = rawType.toLowerCase();
  const props = rule.props || {};
  switch (type) {
    case "input":
      return props.type === "textarea" ? "textarea" : "input";
    case "textarea":
      return "textarea";
    case "inputnumber":
      return "number";
    case "select":
      return "select";
    case "radio":
      return "radio";
    case "checkbox":
      return "checkbox";
    case "datepicker":
      return props.type === "datetime" || props.type === "datetimerange" ? "datetime" : "date";
    case "switch":
      return "switch";
    case "ticketuserselect":
      return props.multiple ? "users" : "user";
    case "ticketprojectselect":
      return "project";
    case "ticketassetselect":
      return "asset";
    case "ticketemailinput":
      return "email";
    case "ticketlinkinput":
      return "link";
    case "ticketrichtext":
      return "rich_text";
    default:
      return "input";
  }
}

function isRuleRequired(rule: any): boolean {
  if (rule.$required) return true;
  if (rule.effect?.required) return true;
  if (Array.isArray(rule.validate)) {
    return rule.validate.some((item: any) => item && (item.required || item.mode === "required"));
  }
  return false;
}

export function ruleToField(rule: any, originals?: Map<string, FormField>): FormField | null {
  if (!rule || typeof rule !== "object") return null;
  const key = String(rule.field ?? "").trim();
  if (!key) return null;
  const props = rule.props || {};
  const type = detectFieldType(rule);
  const base: Partial<FormField> = originals?.get(key) || {};
  const field: FormField = {
    ...base,
    key,
    type,
    label: String(rule.title || base.label || key),
    required: isRuleRequired(rule)
  };
  if (typeof props.placeholder === "string" && props.placeholder !== "") {
    field.placeholder = props.placeholder;
  } else if (!base.placeholder) {
    delete field.placeholder;
  }
  if (OPTION_TYPES.includes(type)) {
    field.options = normalizeOptions(rule.options);
  }
  if (type === "asset") {
    field.props = {
      ...(base.props || {}),
      model_code: props.model_code || base.props?.model_code || "project"
    };
  }
  return field;
}

export function rulesToFields(rawRules: any[], originals?: FormField[]): FormField[] {
  const map = new Map<string, FormField>();
  (originals || []).forEach(field => map.set(field.key, field));
  const fields: FormField[] = [];
  (rawRules || []).forEach(rule => {
    const field = ruleToField(rule, map);
    if (field) fields.push(field);
  });
  return fields;
}

export function readDesignerRules(designer: any): any[] {
  if (!designer) return [];
  try {
    return formCreate.parseJson(formCreate.toJson(designer.getRule()));
  } catch {
    return [];
  }
}

export function validateFields(fields: FormField[]): string {
  const keys = new Set<string>();
  for (let i = 0; i < fields.length; i += 1) {
    const field = fields[i];
    if (!field.label?.trim()) return `第 ${i + 1} 个字段缺少标题`;
    if (!field.key || !/^[A-Za-z_][A-Za-z0-9_]*$/.test(field.key)) {
      return `字段「${field.label || field.key}」的标识不合法（需以字母或下划线开头，仅包含字母、数字、下划线）`;
    }
    if (keys.has(field.key)) return `字段标识重复：${field.key}`;
    keys.add(field.key);
    if (OPTION_TYPES.includes(field.type)) {
      if (!field.options?.length) return `字段「${field.label}」至少需要一个选项`;
      for (const option of field.options) {
        if (option && typeof option === "object") {
          if (
            option.label === "" ||
            option.label === undefined ||
            option.value === "" ||
            option.value === undefined
          ) {
            return `字段「${field.label}」的选项标签和值不能为空`;
          }
        }
      }
    }
  }
  return "";
}

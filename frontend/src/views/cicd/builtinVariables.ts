/** 应用模板内置变量：渲染时由系统自动注入，无需在参数中填写 */
export interface BuiltinVariable {
  /** 变量名，配置文本中以 ${NAME} 引用 */
  name: string;
  /** 变量含义说明 */
  desc: string;
}

export const BUILTIN_VARIABLES: BuiltinVariable[] = [
  { name: "PROJECT", desc: "所属项目（CMDB 项目标识）" },
  { name: "SYSTEM", desc: "所属系统（CMDB 系统标识），发布目录、服务名常用" },
  { name: "APP_NAME", desc: "应用配置名称" },
  { name: "ORIGIN", desc: "部署区域（发布时选择的区域标识）" },
  { name: "ENV", desc: "部署环境（发布时选择的环境标识，如 test/prod）" }
];

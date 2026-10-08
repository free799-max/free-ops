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
  { name: "GIT_URL", desc: "代码仓库地址" },
  { name: "RELEASE_TYPE", desc: "发布类型（server 服务器 / kube 容器）" },
  { name: "DEV_LANGUAGE", desc: "开发语言" },
  { name: "DEV_STAGE", desc: "研发阶段（TEST 测试 / PROD 生产）" },
  {
    name: "GRAY_TYPE",
    desc: "灰度类型（none 不灰度 / canary 金丝雀 / blue_green 蓝绿 / rolling 滚动）"
  },
  { name: "BUILD_REGION", desc: "构建区域" },
  { name: "BUILD_VERSION", desc: "构建环境" },
  { name: "ORIGIN", desc: "部署区域（CMDB 区域标识）" },
  {
    name: "ENV",
    desc: "部署环境（dev 开发 / test 测试 / staging 预发 / prod 生产）"
  }
];
